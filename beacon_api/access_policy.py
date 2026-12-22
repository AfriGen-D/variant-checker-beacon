"""Who may read records in secure mode (settings_secure).

Kept free of DRF imports so settings_secure can import it while Django is
still loading its settings.

With authentication on, every API view defaults to HasBeaconDataAccess: the
caller must be signed in AND hold data access (a superuser, or a member of
the BEACON_DATA_ACCESS_GROUP group). Views that should stay public opt out
one by one with an explicit permission_classes decorator; the allowlist is
pinned by beacon_api/test_secure_access.py.

Boolean mode (settings_boolean) and the plain dev settings do not use this.
"""

DATA_ACCESS_PERMISSION = 'beacon_api.permissions.HasBeaconDataAccess'
PUBLIC_PERMISSION = 'rest_framework.permissions.AllowAny'

# Default group an administrator adds an account to, to grant record access.
DEFAULT_DATA_ACCESS_GROUP = 'beacon-data-access'


def secure_permission_classes(auth_enabled):
    """DEFAULT_PERMISSION_CLASSES for secure mode."""
    if auth_enabled:
        return [DATA_ACCESS_PERMISSION]
    return [PUBLIC_PERMISSION]
