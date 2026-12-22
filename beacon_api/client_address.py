"""
The address a request is attributed to, for rate limits and query logs.

Standalone by design: imports nothing from Django, so the settings module can
call :func:`parse_num_proxies` and the rule can be tested without a database.

Why this exists
---------------
``X-Forwarded-For`` is a list. Each proxy *appends* the address it received
the request from, and anything to the left of what our own proxies appended
was written by the caller. Reading the first entry, as the middleware used to,
therefore keys the rate limit on a value the caller chooses, and DRF's default
(``NUM_PROXIES`` unset) keys on the whole header, which is just as choosable.

On a boolean beacon the per-client rate limit is a disclosure control: it
bounds how many membership questions one client can ask. So the address must
be one the caller cannot set. The only reliable way to know which entry that
is, is for the deployment to declare how many proxies sit in front of the API.

``BEACON_NUM_PROXIES`` follows DRF's ``NUM_PROXIES`` semantics exactly, and
the settings pass the same value to DRF, so both throttles agree:

* unset (``None``): legacy behaviour, the first entry. Kept so that a
  deployment which has not declared its topology does not suddenly put every
  client behind one shared budget (the proxy's own address).
* ``0``: ignore the header, use the peer address (no proxy in front).
* ``N``: the N-th entry from the right, i.e. the address the outermost
  trusted proxy saw.
"""


def parse_num_proxies(raw):
    """Parse the BEACON_NUM_PROXIES setting: '' or None -> None, else an int >= 0."""
    if raw is None:
        return None
    raw = str(raw).strip()
    if raw == "":
        return None
    if not raw.isdigit():
        raise ValueError(
            f"BEACON_NUM_PROXIES must be a whole number of proxies (0 or more), got {raw!r}"
        )
    return int(raw)


def client_address(meta, num_proxies):
    """Return the client address for a request's META mapping.

    Mirrors ``rest_framework.throttling.BaseThrottle.get_ident`` for a set
    ``num_proxies``; for ``None`` it keeps this beacon's historical first-entry
    reading (see the module docstring).
    """
    remote_addr = (meta.get("REMOTE_ADDR") or "").strip()
    xff = meta.get("HTTP_X_FORWARDED_FOR")
    if not xff:
        return remote_addr

    addrs = [a.strip() for a in xff.split(",") if a.strip()]
    if not addrs:
        return remote_addr

    if num_proxies is None:
        return addrs[0]
    if num_proxies == 0:
        return remote_addr
    return addrs[-min(num_proxies, len(addrs))]
