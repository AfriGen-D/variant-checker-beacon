"""
Rate-limit state, and the DRF throttles that use it.

On a boolean beacon the per-client rate limits are a disclosure control: they
bound how many membership questions one client can ask. So a Redis outage must
not lift them. The response cache may ignore Redis errors (a miss costs only
time); the rate-limit counters may not.

:data:`throttle_cache` keeps counters in the ``throttle`` cache alias (errors
not ignored, see beacon_api/cache_config.py) and, when a call to it fails,
in a store local to this process. Both the RateLimitMiddleware and the DRF
throttles below read and write through it, so both limits hold during an
outage. The fallback is per process: with W workers a client can get up to W
times its budget until Redis is back, and counts restart when it switches
over. That is the bound; it is not zero.
"""

import logging
import time
from collections import Counter

from django.conf import settings
from django.core.cache import InvalidCacheBackendError, caches
from django.core.cache.backends.locmem import LocMemCache
from rest_framework.throttling import AnonRateThrottle

logger = logging.getLogger("beacon_api")

THROTTLE_ALIAS = "throttle"
_WARN_EVERY_SECONDS = 60
FALLBACK_MAX_ENTRIES = 200_000


class FallbackThrottleCache:
    """get/set on the throttle alias, or on a per-process store when it fails."""

    def __init__(self, alias=THROTTLE_ALIAS):
        self.alias = alias
        # Room for one counter per client and endpoint across a busy hour;
        # LocMemCache's default of 300 would let clients evict each other.
        self._local = LocMemCache(
            "beacon-throttle-fallback",
            {
                "max_entries": FALLBACK_MAX_ENTRIES,
                "OPTIONS": {"MAX_ENTRIES": FALLBACK_MAX_ENTRIES},
            },
        )
        self._last_warning = None

    def _primary(self):
        try:
            return caches[self.alias]
        except InvalidCacheBackendError:
            # Settings without a dedicated alias (tests, secure mode) keep
            # the counters where they always were.
            return caches["default"]

    def _fell_back(self, exc):
        now = time.monotonic()
        if (
            self._last_warning is None
            or now - self._last_warning >= _WARN_EVERY_SECONDS
        ):
            self._last_warning = now
            logger.warning(
                "Rate-limit store unavailable (%s); counting in this process "
                "until it is back",
                exc.__class__.__name__,
            )

    def get(self, key, default=None):
        # Always consult the local store too: when Redis reads work but writes
        # fail (read-only replica, out of memory) the counts live only here,
        # and reading Redis alone would never see them.
        local = self._local.get(key, None)
        try:
            remote = self._primary().get(key, None)
        except Exception as exc:
            self._fell_back(exc)
            remote = None
        value = _stricter(remote, local)
        return default if value is None else value

    def set(self, key, value, timeout=None):
        try:
            self._primary().set(key, value, timeout)
            # The value written already includes what the local store held
            # (get merged both), so the local copy is now redundant.
            self._local.delete(key)
            return
        except Exception as exc:
            self._fell_back(exc)
        self._local.set(key, value, timeout)

    def clear_fallback(self):
        """Empty the per-process store (tests)."""
        self._local.clear()


def _stricter(a, b):
    """Of two stored counters, the one that has spent more of the budget.

    Middleware counters are ints; DRF throttle histories are lists of
    timestamps. Anything else: prefer the remote value (``a``).
    """
    if a is None:
        return b
    if b is None:
        return a
    if isinstance(a, int) and isinstance(b, int):
        return max(a, b)
    if isinstance(a, list) and isinstance(b, list):
        # DRF histories, newest first. Merge rather than pick the longer one,
        # so a long stale list cannot hide newer hits recorded elsewhere: the
        # union keeping each timestamp's larger multiplicity.
        merged = Counter(a) | Counter(b)
        return sorted(merged.elements(), reverse=True)
    return a


throttle_cache = FallbackThrottleCache()


class BeaconAnonRateThrottle(AnonRateThrottle):
    """DRF's anonymous throttle, with its state in :data:`throttle_cache`."""

    cache = throttle_cache


class QueryRateThrottle(BeaconAnonRateThrottle):
    """Throttle for query endpoints.

    The rate comes from BEACON_RATE_LIMITS['query'] (RATELIMIT_QUERY_ENDPOINT),
    default 50/hour. It used to be a hardcoded class attribute, so raising
    RATELIMIT_QUERY_ENDPOINT on a loopback-only instance changed the middleware
    limit but not this one, and the API kept answering 429.

    ``scope`` is its own cache namespace. Inherited from AnonRateThrottle it was
    ``anon``, i.e. the same ``throttle_anon_<ip>`` history as every metadata
    view, so the Beacon Network's health polling (/info, /datasets, 24 requests
    an hour) spent half of the 50-query budget. Health polling now counts only
    against the default anon throttle, and queries only against this one.
    X-Beacon-Aggregator is deliberately NOT used to exempt anyone: any caller
    can send it.
    """

    scope = "query"

    def get_rate(self):
        return getattr(settings, "BEACON_RATE_LIMITS", {}).get("query") or "50/hour"
