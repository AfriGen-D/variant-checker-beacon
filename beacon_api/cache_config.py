"""
The Redis cache settings for boolean mode.

Standalone by design (no Django import) so the settings module can call it and
a test can hand the same dict to Django pointed at an unreachable Redis
(beacon_api/test_cache_outage.py).

Redis is an accelerator here, never the source of an answer: every query
resolves against MongoDB, and /api/health reports a cache failure as
'degraded' with HTTP 200 for that reason. So a Redis error is ignored (a read
is a miss, a write is skipped) instead of raised. Raised, it turned every
throttled or cache_page view into a 500 while health said the beacon was up.

The trade-off, stated: while Redis is down the DRF throttle and the rate-limit
middleware both see an empty history, so rate limiting is off until Redis is
back (the middleware already failed open on errors). The outage stays visible:
/api/health reads 'degraded', and the ignored errors are logged
(DJANGO_REDIS_LOG_IGNORED_EXCEPTIONS in the settings).
"""


def redis_cache_settings(host, port, timeout, key_prefix):
    return {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': f'redis://{host}:{port}/0',
            'OPTIONS': {
                'CLIENT_CLASS': 'django_redis.client.DefaultClient',
                'SOCKET_CONNECT_TIMEOUT': 5,
                'SOCKET_TIMEOUT': 5,
                'IGNORE_EXCEPTIONS': True,
            },
            'KEY_PREFIX': key_prefix,
            'TIMEOUT': timeout,
        }
    }
