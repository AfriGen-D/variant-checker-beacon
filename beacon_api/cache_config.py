"""
The Redis cache settings for boolean mode.

Standalone by design (no Django import) so the settings module can call it and
a test can hand the same dict to Django pointed at an unreachable Redis
(beacon_api/test_cache_outage.py).

Two aliases on the same Redis, because the two uses fail differently:

* ``default`` holds cached responses. Redis is an accelerator here, never the
  source of an answer (every query resolves against MongoDB, and /api/health
  reports a cache failure as 'degraded' with HTTP 200), so its errors are
  ignored: a read is a miss, a write is skipped. Raised, they turned every
  throttled or cache_page view into a 500 while health said the beacon was up.
* ``throttle`` holds rate-limit counters. On a boolean beacon those are a
  disclosure control, so an outage must not lift them: errors here are NOT
  ignored, and beacon_api/throttling.py falls back to a per-process store
  when the alias fails.

Socket timeouts are sub-second: a request makes several cache calls, and a
hung Redis must not cost seconds each. The ignored errors are logged
(DJANGO_REDIS_LOG_IGNORED_EXCEPTIONS in the settings).
"""


#: Per cache call. A loopback or LAN Redis answers in well under a millisecond.
SOCKET_TIMEOUT_SECONDS = 0.5

#: Throttle counters are not release-scoped: a deploy must not reset budgets.
THROTTLE_KEY_PREFIX = 'beacon_throttle'


def _redis(host, port, timeout, key_prefix, ignore_exceptions):
    return {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': f'redis://{host}:{port}/0',
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'SOCKET_CONNECT_TIMEOUT': SOCKET_TIMEOUT_SECONDS,
            'SOCKET_TIMEOUT': SOCKET_TIMEOUT_SECONDS,
            'IGNORE_EXCEPTIONS': ignore_exceptions,
        },
        'KEY_PREFIX': key_prefix,
        'TIMEOUT': timeout,
    }


def redis_cache_settings(host, port, timeout, key_prefix):
    return {
        'default': _redis(host, port, timeout, key_prefix, ignore_exceptions=True),
        'throttle': _redis(host, port, timeout, THROTTLE_KEY_PREFIX, ignore_exceptions=False),
    }
