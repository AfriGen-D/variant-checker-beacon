"""Permission classes for secure mode. See beacon_api/access_policy.py."""
from django.conf import settings
from rest_framework.permissions import BasePermission

from .access_policy import DEFAULT_DATA_ACCESS_GROUP


def data_access_group():
    return getattr(settings, 'BEACON_DATA_ACCESS_GROUP', DEFAULT_DATA_ACCESS_GROUP)


def user_has_data_access(user):
    """True only for an active, signed-in superuser or data-access group member."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    if not getattr(user, 'is_active', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    group = data_access_group()
    if not group:
        return False
    return user.groups.filter(name=group).exists()


class HasBeaconDataAccess(BasePermission):
    """Deny by default: every method needs a signed-in account with data access.

    Being signed in is not enough; an administrator grants access by adding
    the account to the data-access group.
    """

    message = 'This account does not have access to Beacon records.'

    def has_permission(self, request, view):
        return user_has_data_access(getattr(request, 'user', None))


class SelfRegistrationEnabled(BasePermission):
    """Self-registration is closed unless BEACON_SELF_REGISTRATION_ENABLED is true."""

    message = 'Self-registration is disabled on this beacon.'

    def has_permission(self, request, view):
        return bool(getattr(settings, 'BEACON_SELF_REGISTRATION_ENABLED', False))


# Dataset fields /info shows a caller without data access in secure mode.
# Beacon /info is public discovery metadata; sizes, coverage and contacts are not.
PUBLIC_DATASET_FIELDS = ('_id', 'id', 'name', 'description', 'assembly_id', 'dataset_type')


def datasets_for_info(request, datasets):
    """Serialised datasets for /info, trimmed for callers without data access.

    Applies only when authentication is on (secure mode). Settings without
    FEATURE_AUTHENTICATION_ENABLED, or with it off, return the list unchanged.
    """
    if not getattr(settings, 'FEATURE_AUTHENTICATION_ENABLED', False):
        return datasets
    if user_has_data_access(getattr(request, 'user', None)):
        return datasets
    return [{k: d[k] for k in PUBLIC_DATASET_FIELDS if k in d} for d in datasets]
