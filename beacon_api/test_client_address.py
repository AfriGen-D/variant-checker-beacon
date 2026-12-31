"""
Which address a request is counted against, for rate limits and query logs.

The rate limit is a disclosure control on a boolean beacon (it bounds how many
membership questions one client can ask), so the address it keys on must be
one the caller cannot choose. These tests pin that down with a configured
number of trusted proxies, the same convention as DRF's ``NUM_PROXIES``.

    python -m unittest beacon_api.test_client_address
"""

import unittest

from django.conf import settings

if not settings.configured:
    settings.configure(
        DEBUG=True,
        SECRET_KEY="test-only",
        CACHES={
            "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
        },
        BEACON_RATE_LIMITS={},
    )
    import django

    django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import RequestFactory, override_settings  # noqa: E402

from beacon_api.client_address import client_address, parse_num_proxies  # noqa: E402
from beacon_api.middleware import QueryLogMiddleware, RateLimitMiddleware  # noqa: E402

PROXY = "10.0.0.2"
CLIENT = "196.24.1.7"


def meta(xff=None, remote=PROXY):
    m = {"REMOTE_ADDR": remote}
    if xff is not None:
        m["HTTP_X_FORWARDED_FOR"] = xff
    return m


class ClientAddressTests(unittest.TestCase):
    def test_one_trusted_proxy_takes_the_address_it_appended(self):
        # The caller sent its own X-Forwarded-For; the proxy appended the real one.
        self.assertEqual(client_address(meta(f"6.6.6.6, {CLIENT}"), 1), CLIENT)

    def test_two_trusted_proxies(self):
        self.assertEqual(
            client_address(meta(f"6.6.6.6, {CLIENT}, 172.16.0.9"), 2), CLIENT
        )

    def test_zero_trusted_proxies_ignores_the_header(self):
        self.assertEqual(client_address(meta(f"6.6.6.6, {CLIENT}"), 0), PROXY)

    def test_no_header_falls_back_to_the_peer(self):
        self.assertEqual(client_address(meta(None), 1), PROXY)

    def test_more_proxies_than_entries_takes_the_first(self):
        self.assertEqual(client_address(meta(CLIENT), 3), CLIENT)

    def test_unconfigured_keeps_the_legacy_first_entry(self):
        # Unchanged behaviour until a deployment declares its proxy count.
        self.assertEqual(client_address(meta(f"6.6.6.6, {CLIENT}"), None), "6.6.6.6")

    def test_blank_entries_are_ignored(self):
        self.assertEqual(client_address(meta(f"6.6.6.6,, {CLIENT} ,"), 1), CLIENT)


class ParseNumProxiesTests(unittest.TestCase):
    def test_values(self):
        self.assertIsNone(parse_num_proxies(""))
        self.assertIsNone(parse_num_proxies(None))
        self.assertEqual(parse_num_proxies("0"), 0)
        self.assertEqual(parse_num_proxies(" 2 "), 2)

    def test_rejects_nonsense(self):
        for raw in ("-1", "two", "1.5"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_num_proxies(raw)


class SpoofedHeaderDoesNotBuyBudgetTests(unittest.TestCase):
    """Rotating the caller-supplied header must not reset the budget."""

    def setUp(self):
        overrides = override_settings(
            BEACON_NUM_PROXIES=1,
            BEACON_RATE_LIMITS={"variants": "3/hour"},
            BEACON_API_ID="org.test.beacon",
        )
        overrides.enable()
        self.addCleanup(overrides.disable)
        cache.clear()
        self.factory = RequestFactory()

    def _request(self, spoof):
        return self.factory.get(
            "/api/g_variants",
            HTTP_X_FORWARDED_FOR=f"{spoof}, {CLIENT}",
            REMOTE_ADDR=PROXY,
        )

    def test_middleware_blocks_after_limit_whatever_the_header_says(self):
        mw = RateLimitMiddleware(lambda request: "served")
        answers = [mw(self._request(f"6.6.6.{i}")) for i in range(4)]
        self.assertEqual(answers[:3], ["served"] * 3)
        self.assertEqual(getattr(answers[3], "status_code", None), 429)

    def test_query_log_records_the_real_client(self):
        self.assertEqual(
            QueryLogMiddleware._client_ip(self._request("6.6.6.6")), CLIENT
        )



class UnsetProxyCountIsLoudTests(unittest.TestCase):
    """Unset keeps the old reading, so the process must say so at startup."""

    def _start(self, **overrides):
        with override_settings(**overrides):
            with self.assertLogs("beacon_api", level="WARNING") as logs:
                RateLimitMiddleware(lambda request: None)
                # assertLogs needs at least one record; this one is harmless.
                import logging

                logging.getLogger("beacon_api").warning("probe")
        return [r for r in logs.output if "probe" not in r]

    def test_unset_warns_once_at_startup(self):
        lines = self._start(BEACON_NUM_PROXIES=None)
        self.assertEqual(len(lines), 1)
        self.assertIn("BEACON_NUM_PROXIES", lines[0])

    def test_set_is_quiet(self):
        self.assertEqual(self._start(BEACON_NUM_PROXIES=1), [])


if __name__ == "__main__":
    unittest.main()
