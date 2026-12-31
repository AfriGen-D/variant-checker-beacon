"""Response cache for /api/query (views.beacon_query).

The key carries the caller's identity, so an answer computed for one account
is never served to another. An anonymous caller keeps the original key.
Boolean mode does not use this cache (views_boolean has its own paths).
"""
import hashlib
import json
import logging
from functools import wraps

from django.conf import settings
from rest_framework.response import Response

logger = logging.getLogger('beacon_api')


def _caller_scope(request):
    user = getattr(request, 'user', None)
    if user is not None and getattr(user, 'is_authenticated', False):
        return f"u{user.pk}_"
    return ''


def query_cache_key(request):
    """Cache key from the caller and the query parameters or request body."""
    if request.method == 'GET':
        params = request.GET
    else:  # POST method
        params = request.data

    param_str = json.dumps(dict(params), sort_keys=True)
    key = hashlib.md5(param_str.encode()).hexdigest()
    return f"beacon_query_{_caller_scope(request)}{key}"


def cache_beacon_query(timeout=None):
    """Custom cache decorator for beacon queries."""
    timeout = timeout or getattr(settings, 'CACHE_TIMEOUT', 300)

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            # Skip cache in test environment or debug mode if requested
            if getattr(settings, 'TESTING', False) or (settings.DEBUG and request.GET.get('nocache') == 'true'):
                return view_func(request, *args, **kwargs)

            cache_key = query_cache_key(request)

            from django.core.cache import cache
            cached = cache.get(cache_key)

            if cached is not None:
                logger.debug(f"Cache hit for key: {cache_key}")
                data, status_code = cached
                return Response(data, status=status_code)

            logger.debug(f"Cache miss for key: {cache_key}")
            response = view_func(request, *args, **kwargs)

            # Cache the payload, not the Response object: inside an @api_view
            # handler the Response has no renderer yet, so it cannot be
            # rendered (or pickled) here. Only successful answers are kept.
            if isinstance(response, Response) and 200 <= response.status_code < 300:
                cache.set(cache_key, (response.data, response.status_code), timeout)

            return response
        return _wrapped_view
    return decorator
