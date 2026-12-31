"""Secure mode denies record access by default.

Secure mode (settings_secure, authentication on) is not what production runs;
production runs Boolean mode (settings_boolean), which these tests leave alone.
What secure mode must enforce:

* No anonymous request reads entity records, by GET or POST.
* Signing in is not enough: an account reads records only when an
  administrator has put it in the data-access group (or it is a superuser).
* Self-registration is off unless the deployment turns it on, and an account
  it creates holds no data access.
* A cached query answer is only ever served back to the caller it was
  computed for.

Needs Django + DRF + djangorestframework-simplejwt (no database, no Mongo):

    python3 -m unittest beacon_api.test_secure_access -v
"""

import ast
import pathlib
import unittest

from django.conf import settings

if not settings.configured:
    settings.configure(
        DEBUG=False,
        SECRET_KEY="test-only",
        ALLOWED_HOSTS=["*"],
        INSTALLED_APPS=[
            "django.contrib.auth",
            "django.contrib.contenttypes",
            "rest_framework",
        ],
        DATABASES={
            "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
        },
        CACHES={
            "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
        },
    )
    import django

    django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import SimpleTestCase, override_settings  # noqa: E402
from rest_framework.decorators import api_view, permission_classes  # noqa: E402
from rest_framework.response import Response  # noqa: E402
from rest_framework.test import APIRequestFactory, force_authenticate  # noqa: E402

from beacon_api.access_policy import (  # noqa: E402
    DATA_ACCESS_PERMISSION,
    secure_permission_classes,
)
from beacon_api.permissions import (  # noqa: E402
    HasBeaconDataAccess,
    SelfRegistrationEnabled,
)
from beacon_api.query_cache import cache_beacon_query, query_cache_key  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
NO_AUTH = override_settings(
    REST_FRAMEWORK={
        "DEFAULT_AUTHENTICATION_CLASSES": [],
        "UNAUTHENTICATED_USER": None,
    }
)


class _Groups:
    def __init__(self, names):
        self._names = set(names)
        self._wanted = None

    def filter(self, name=None):
        found = _Groups(self._names & {name})
        return found

    def exists(self):
        return bool(self._names)


class StubUser:
    """Enough of a Django user for a permission check, with no database."""

    def __init__(
        self, pk=1, groups=(), active=True, superuser=False, authenticated=True
    ):
        self.pk = pk
        self.id = pk
        self.is_active = active
        self.is_superuser = superuser
        self.is_authenticated = authenticated
        self.is_anonymous = not authenticated
        self.groups = _Groups(groups)


class Anonymous(StubUser):
    def __init__(self):
        super().__init__(pk=None, authenticated=False, active=False)


factory = APIRequestFactory()


@api_view(["GET", "POST"])
@permission_classes([HasBeaconDataAccess])
def records(request):
    return Response({"records": ["full record"]})


def _call(method, user=None):
    request = getattr(factory, method)("/api/individuals", {}, format="json")
    if user is not None:
        force_authenticate(request, user=user)
    return records(request)


class SecureDefaultPermissionTests(unittest.TestCase):
    def test_authentication_on_defaults_to_the_data_access_permission(self):
        self.assertEqual(secure_permission_classes(True), [DATA_ACCESS_PERMISSION])

    def test_the_default_never_lets_an_anonymous_read_through(self):
        classes = secure_permission_classes(True)
        self.assertNotIn(
            "rest_framework.permissions.IsAuthenticatedOrReadOnly", classes
        )
        self.assertNotIn("rest_framework.permissions.AllowAny", classes)

    def test_authentication_off_keeps_public_access(self):
        self.assertEqual(
            secure_permission_classes(False), ["rest_framework.permissions.AllowAny"]
        )

    def test_settings_secure_takes_its_default_from_the_policy(self):
        source = (ROOT / "beacon_project" / "settings_secure.py").read_text()
        self.assertIn(
            "secure_permission_classes(FEATURE_AUTHENTICATION_ENABLED)", source
        )
        self.assertNotIn("IsAuthenticatedOrReadOnly", source)

    def test_the_dotted_path_names_the_real_class(self):
        module, _, name = DATA_ACCESS_PERMISSION.rpartition(".")
        self.assertEqual(module, HasBeaconDataAccess.__module__)
        self.assertEqual(name, HasBeaconDataAccess.__name__)


@NO_AUTH
@override_settings(BEACON_DATA_ACCESS_GROUP="beacon-data-access")
class RecordAccessTests(SimpleTestCase):
    def test_anonymous_get_is_refused(self):
        self.assertIn(_call("get").status_code, (401, 403))

    def test_anonymous_post_is_refused(self):
        self.assertIn(_call("post").status_code, (401, 403))

    def test_a_signed_in_account_without_the_group_is_refused(self):
        self.assertEqual(_call("get", StubUser()).status_code, 403)

    def test_an_account_in_another_group_is_refused(self):
        self.assertEqual(_call("get", StubUser(groups=["newsletter"])).status_code, 403)

    def test_an_account_in_the_data_access_group_reads_records(self):
        response = _call("get", StubUser(groups=["beacon-data-access"]))
        self.assertEqual(response.status_code, 200)

    def test_an_inactive_account_is_refused_even_in_the_group(self):
        user = StubUser(groups=["beacon-data-access"], active=False)
        self.assertEqual(_call("get", user).status_code, 403)

    def test_a_superuser_reads_records(self):
        self.assertEqual(_call("get", StubUser(superuser=True)).status_code, 200)

    @override_settings(BEACON_DATA_ACCESS_GROUP="")
    def test_an_empty_group_setting_admits_nobody_but_superusers(self):
        self.assertEqual(_call("get", StubUser(groups=[""])).status_code, 403)


VIEWS_PUBLIC_IN_SECURE_MODE = {
    "beacon_info",
    "service_info",
    "configuration",
    "entry_types",
    "beacon_map",
    "health_check",
}


def _decorator_names(node):
    names = set()
    for dec in node.decorator_list:
        if (
            isinstance(dec, ast.Call)
            and getattr(dec.func, "id", None) == "permission_classes"
        ):
            for arg in dec.args:
                for elt in getattr(arg, "elts", []):
                    names.add(getattr(elt, "id", None) or getattr(elt, "attr", None))
    return names


class PublicEndpointAllowlistTests(unittest.TestCase):
    """Only Beacon metadata endpoints opt out of the secure-mode default."""

    def setUp(self):
        tree = ast.parse((ROOT / "beacon_api" / "views.py").read_text())
        self.views = {
            node.name: _decorator_names(node)
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and any(
                isinstance(d, ast.Call) and getattr(d.func, "id", None) == "api_view"
                for d in node.decorator_list
            )
        }

    def test_metadata_endpoints_are_public(self):
        for name in VIEWS_PUBLIC_IN_SECURE_MODE - {"service_info"}:
            self.assertIn("AllowAny", self.views.get(name, set()), name)

    def test_health_stays_public(self):
        # Container healthchecks and uptime probes call /api/health without
        # credentials (curl -f in the compose files). Under the deny default a
        # 401 there marks the API unhealthy and a deploy rolls it back.
        self.assertIn("AllowAny", self.views.get("health_check", set()))

    def test_no_record_endpoint_opts_out_of_the_default(self):
        opted_out = {name for name, perms in self.views.items() if perms}
        self.assertLessEqual(opted_out, VIEWS_PUBLIC_IN_SECURE_MODE)
        for name in (
            "individuals_list",
            "individual_detail",
            "variant_list",
            "biosamples_list",
            "cohorts_list",
            "analyses_list",
            "datasets_list",
            "beacon_query",
        ):
            self.assertIn(name, self.views)
            self.assertNotIn(name, opted_out)


@NO_AUTH
class SelfRegistrationTests(SimpleTestCase):
    def _register(self):
        from beacon_api.authentication import register

        request = factory.post(
            "/api/auth/register/",
            {
                "username": "someone",
                "email": "someone@example.org",
                "password": "x",
                "password_confirm": "x",
            },
            format="json",
        )
        return register(request)

    def test_registration_is_off_by_default(self):
        self.assertEqual(self._register().status_code, 403)

    @override_settings(BEACON_SELF_REGISTRATION_ENABLED=False)
    def test_registration_is_off_when_disabled(self):
        self.assertEqual(self._register().status_code, 403)

    @override_settings(BEACON_SELF_REGISTRATION_ENABLED=True)
    def test_the_gate_opens_only_when_enabled(self):
        request = factory.post("/api/auth/register/")
        self.assertTrue(SelfRegistrationEnabled().has_permission(request, None))

    def test_the_register_view_carries_the_gate(self):
        from beacon_api.authentication import register

        self.assertIn(SelfRegistrationEnabled, register.cls.permission_classes)

    @override_settings(BEACON_DATA_ACCESS_GROUP="beacon-data-access")
    def test_a_fresh_account_holds_no_data_access(self):
        fresh = StubUser(pk=99)  # what register() creates: no groups, not superuser
        request = factory.get("/api/individuals")
        request.user = fresh
        self.assertFalse(HasBeaconDataAccess().has_permission(request, None))


class _Req:
    def __init__(self, user, params, method="GET"):
        self.method = method
        self.GET = params
        self.data = params
        self.user = user


class CacheKeyTests(unittest.TestCase):
    PARAMS = {"referenceName": "1", "start": "100"}

    def test_two_users_asking_the_same_query_get_different_keys(self):
        a = query_cache_key(_Req(StubUser(pk=1), self.PARAMS))
        b = query_cache_key(_Req(StubUser(pk=2), self.PARAMS))
        self.assertNotEqual(a, b)

    def test_a_user_and_an_anonymous_caller_get_different_keys(self):
        a = query_cache_key(_Req(StubUser(pk=1), self.PARAMS))
        anon = query_cache_key(_Req(Anonymous(), self.PARAMS))
        self.assertNotEqual(a, anon)

    def test_the_same_user_and_query_hit_the_same_key(self):
        self.assertEqual(
            query_cache_key(_Req(StubUser(pk=1), self.PARAMS)),
            query_cache_key(_Req(StubUser(pk=1), dict(self.PARAMS))),
        )

    def test_the_anonymous_key_is_unchanged(self):
        import hashlib
        import json

        expected = (
            "beacon_query_"
            + hashlib.md5(json.dumps(self.PARAMS, sort_keys=True).encode()).hexdigest()
        )
        self.assertEqual(query_cache_key(_Req(Anonymous(), self.PARAMS)), expected)
        self.assertEqual(query_cache_key(_Req(None, self.PARAMS)), expected)


@NO_AUTH
@override_settings(TESTING=False, DEBUG=False, CACHE_TIMEOUT=60)
class CachedAnswerIsolationTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_one_users_cached_answer_is_not_served_to_another(self):
        @api_view(["GET"])
        @cache_beacon_query()
        def query(request):
            return Response({"for": request.user.pk})

        first = factory.get("/api/query", {"referenceName": "1"})
        force_authenticate(first, user=StubUser(pk=1))
        second = factory.get("/api/query", {"referenceName": "1"})
        force_authenticate(second, user=StubUser(pk=2))

        self.assertEqual(query(first).data, {"for": 1})
        self.assertEqual(query(second).data, {"for": 2})

    def test_a_repeat_query_by_the_same_user_is_served_from_cache(self):
        calls = []

        @api_view(["GET"])
        @cache_beacon_query()
        def query(request):
            calls.append(1)
            return Response({"n": len(calls)})

        for _ in range(2):
            request = factory.get("/api/query", {"referenceName": "2"})
            force_authenticate(request, user=StubUser(pk=7))
            response = query(request)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, {"n": 1})
        self.assertEqual(len(calls), 1)

    def test_an_error_answer_is_not_cached(self):
        calls = []

        @api_view(["GET"])
        @cache_beacon_query()
        def query(request):
            calls.append(1)
            return Response({"error": "x"}, status=400)

        for _ in range(2):
            request = factory.get("/api/query", {"referenceName": "3"})
            force_authenticate(request, user=StubUser(pk=7))
            self.assertEqual(query(request).status_code, 400)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()


FULL_DATASET = {
    "_id": "ds1",
    "name": "Dataset one",
    "description": "About it",
    "assembly_id": "GRCh38",
    "dataset_type": "genomics",
    "contact_info": {"email": "someone@example.org"},
    "dataset_size": {"samples": 12},
    "coverage": {"mean": 30},
    "create_date": {"$date": 1},
}


class InfoDatasetDisclosureTests(unittest.TestCase):
    """/info in secure mode shows anonymous callers public fields only."""

    def _req(self, user):
        request = factory.get("/api/info")
        request.user = user
        return request

    @override_settings(FEATURE_AUTHENTICATION_ENABLED=True)
    def test_anonymous_sees_only_the_public_fields(self):
        from beacon_api.permissions import datasets_for_info
        out = datasets_for_info(self._req(Anonymous()), [FULL_DATASET])
        self.assertEqual(set(out[0]), {"_id", "name", "description", "assembly_id", "dataset_type"})

    @override_settings(FEATURE_AUTHENTICATION_ENABLED=True,
                       BEACON_DATA_ACCESS_GROUP="beacon-data-access")
    def test_a_signed_in_account_without_access_sees_only_public_fields(self):
        from beacon_api.permissions import datasets_for_info
        out = datasets_for_info(self._req(StubUser()), [FULL_DATASET])
        self.assertNotIn("contact_info", out[0])
        self.assertNotIn("dataset_size", out[0])
        self.assertNotIn("coverage", out[0])

    @override_settings(FEATURE_AUTHENTICATION_ENABLED=True,
                       BEACON_DATA_ACCESS_GROUP="beacon-data-access")
    def test_an_account_with_data_access_sees_the_full_document(self):
        from beacon_api.permissions import datasets_for_info
        user = StubUser(groups=["beacon-data-access"])
        self.assertEqual(datasets_for_info(self._req(user), [FULL_DATASET]), [FULL_DATASET])

    @override_settings(FEATURE_AUTHENTICATION_ENABLED=False)
    def test_with_authentication_off_nothing_is_filtered(self):
        from beacon_api.permissions import datasets_for_info
        self.assertEqual(datasets_for_info(self._req(Anonymous()), [FULL_DATASET]), [FULL_DATASET])

    def test_settings_without_the_flag_are_not_filtered(self):
        from beacon_api.permissions import datasets_for_info
        self.assertEqual(datasets_for_info(self._req(Anonymous()), [FULL_DATASET]), [FULL_DATASET])

    def test_beacon_info_passes_its_datasets_through_the_filter(self):
        tree = ast.parse((ROOT / "beacon_api" / "views.py").read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "beacon_info")
        calls = {getattr(c.func, "id", None) for c in ast.walk(fn) if isinstance(c, ast.Call)}
        self.assertIn("datasets_for_info", calls)
