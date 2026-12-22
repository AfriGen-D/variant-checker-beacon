"""
A Redis outage degrades the beacon; it does not take every query down.

/api/health already reports a cache failure as 'degraded' with HTTP 200,
because queries resolve against MongoDB. The query views disagreed: the DRF
throttle and cache_page both read Redis on every request, so an unreachable
Redis turned each of them into a 500. These tests point the real boolean-mode
cache settings at a port nothing listens on.

    python -m unittest beacon_api.test_cache_outage
"""

import unittest
from unittest import mock

from django.conf import settings

if not settings.configured:
    settings.configure(
        DEBUG=False,
        SECRET_KEY="test-only",
        ALLOWED_HOSTS=["*"],
        CACHES={
            "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
        },
        BEACON_RATE_LIMITS={},
    )
    import django

    django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, override_settings  # noqa: E402
from django.views.decorators.cache import cache_page  # noqa: E402
from rest_framework.decorators import (  # noqa: E402
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny  # noqa: E402
from rest_framework.response import Response  # noqa: E402

from beacon_api.cache_config import redis_cache_settings  # noqa: E402
from beacon_api.middleware import RateLimitMiddleware  # noqa: E402
from beacon_api.throttling import (  # noqa: E402
    BeaconAnonRateThrottle,
    QueryRateThrottle,
    _stricter,
    throttle_cache,
)

# Port 1 on loopback: nothing listens there, so every connect is refused at once.
UNREACHABLE = redis_cache_settings("127.0.0.1", 1, 300, "beacon_boolean:test")


class Hourly(BeaconAnonRateThrottle):
    rate = "100/hour"


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([Hourly])
@cache_page(60)
def answering_view(request):
    return Response({"exists": True})


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([QueryRateThrottle])
def query_view(request):
    return Response({"exists": True})


class RedisOutageTests(unittest.TestCase):
    def setUp(self):
        overrides = override_settings(
            CACHES=UNREACHABLE,
            ALLOWED_HOSTS=["*"],
            # No auth apps in this minimal settings module; boolean mode is
            # anonymous anyway.
            REST_FRAMEWORK={"UNAUTHENTICATED_USER": None},
            BEACON_RATE_LIMITS={"query": "3/hour", "variants": "3/hour"},
            BEACON_API_ID="org.test.beacon",
        )
        overrides.enable()
        self.addCleanup(overrides.disable)
        throttle_cache.clear_fallback()

    def test_cache_reads_and_writes_do_not_raise(self):
        cache.set("k", "v", 10)
        self.assertIsNone(cache.get("k"))

    def test_a_throttled_cached_view_still_answers(self):
        response = answering_view(RequestFactory().get("/api/g_variants"))
        self.assertEqual(response.status_code, 200)

    def test_the_health_probe_still_sees_the_cache_as_down(self):
        # The health view compares a read-back; with errors ignored the read
        # returns None, so it still reports 'degraded' rather than 'healthy'.
        cache.set("health_check", "test", 10)
        self.assertNotEqual(cache.get("health_check"), "test")

    def test_the_query_throttle_still_holds(self):
        # Rate limits are a disclosure control: a Redis outage must not lift
        # them. Their state falls back to a per-process store instead.
        codes = [
            query_view(
                RequestFactory().get("/api/g_variants", REMOTE_ADDR="196.24.1.7")
            ).status_code
            for _ in range(4)
        ]
        self.assertEqual(codes, [200, 200, 200, 429])

    def test_the_rate_limit_middleware_still_holds(self):
        mw = RateLimitMiddleware(lambda request: "served")
        answers = [
            mw(RequestFactory().get("/api/g_variants", REMOTE_ADDR="196.24.1.7"))
            for _ in range(4)
        ]
        self.assertEqual(answers[:3], ["served"] * 3)
        self.assertEqual(getattr(answers[3], "status_code", None), 429)


class _ReadOnlyStore:
    """Reads answer (with nothing stored); writes fail, as on a read-only replica."""

    def get(self, key, default=None):
        return default

    def set(self, *args, **kwargs):
        raise ConnectionError("READONLY")


class WritesFailReadsWorkTests(unittest.TestCase):
    def setUp(self):
        overrides = override_settings(
            BEACON_RATE_LIMITS={"variants": "3/hour"},
            BEACON_API_ID="org.test.beacon",
            ALLOWED_HOSTS=["*"],
        )
        overrides.enable()
        self.addCleanup(overrides.disable)
        throttle_cache.clear_fallback()
        patcher = mock.patch.object(
            throttle_cache, "_primary", return_value=_ReadOnlyStore()
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reads_see_the_fallback_writes(self):
        throttle_cache.set("k", 2, 60)
        self.assertEqual(throttle_cache.get("k", 0), 2)

    def test_the_rate_limit_middleware_still_holds(self):
        mw = RateLimitMiddleware(lambda request: "served")
        answers = [
            mw(RequestFactory().get("/api/g_variants", REMOTE_ADDR="196.24.1.7"))
            for _ in range(4)
        ]
        self.assertEqual(getattr(answers[3], "status_code", None), 429)

    def test_fallback_holds_many_clients(self):
        self.assertGreaterEqual(throttle_cache._local._max_entries, 100_000)


class MergeTests(unittest.TestCase):
    def setUp(self):
        throttle_cache.clear_fallback()

    def test_histories_merge_newest_first(self):
        stale_remote = [10.0, 9.0, 8.0, 7.0]
        newer_local = [20.0, 19.0, 10.0]
        self.assertEqual(
            _stricter(stale_remote, newer_local),
            [20.0, 19.0, 10.0, 9.0, 8.0, 7.0],
        )

    def test_repeated_timestamps_keep_the_larger_count(self):
        self.assertEqual(_stricter([5.0, 5.0], [5.0]), [5.0, 5.0])

    def test_counts_take_the_larger(self):
        self.assertEqual(_stricter(2, 5), 5)

    def test_a_successful_write_drops_the_local_copy(self):
        throttle_cache._local.set("k", [1.0], 60)
        store = {}

        class _Working:
            def get(self, key, default=None):
                return store.get(key, default)

            def set(self, key, value, timeout=None):
                store[key] = value

        with mock.patch.object(throttle_cache, "_primary", return_value=_Working()):
            throttle_cache.set("k", [2.0, 1.0], 60)
        self.assertIsNone(throttle_cache._local.get("k"))
        self.assertEqual(store["k"], [2.0, 1.0])


class CacheSettingsShapeTests(unittest.TestCase):
    def test_throttle_state_is_not_silently_dropped(self):
        throttle = UNREACHABLE["throttle"]["OPTIONS"]
        self.assertFalse(throttle.get("IGNORE_EXCEPTIONS", False))
        self.assertTrue(UNREACHABLE["default"]["OPTIONS"]["IGNORE_EXCEPTIONS"])

    def test_socket_timeouts_are_sub_second(self):
        for alias in ("default", "throttle"):
            for key in ("SOCKET_CONNECT_TIMEOUT", "SOCKET_TIMEOUT"):
                with self.subTest(alias=alias, key=key):
                    self.assertLess(UNREACHABLE[alias]["OPTIONS"][key], 1)


if __name__ == "__main__":
    unittest.main()
