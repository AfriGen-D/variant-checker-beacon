from django.conf import settings
from django.core.cache import cache
from rest_framework.throttling import AnonRateThrottle


class _Current:
    """Stub: what main does today (the default cache, no fallback)."""

    def get(self, *a, **k):
        return cache.get(*a, **k)

    def set(self, *a, **k):
        return cache.set(*a, **k)

    def clear_fallback(self):
        pass


throttle_cache = _Current()


class BeaconAnonRateThrottle(AnonRateThrottle):
    pass


class QueryRateThrottle(AnonRateThrottle):
    scope = "query"

    def get_rate(self):
        return getattr(settings, "BEACON_RATE_LIMITS", {}).get("query") or "50/hour"
