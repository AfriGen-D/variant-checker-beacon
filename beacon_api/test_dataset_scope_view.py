"""
g_variants with datasetIds answers for the named datasets only, end to end.

test_capabilities covers datasets_in_scope on its own; this drives
variant_query_boolean with Variant and Dataset stubbed, so the wiring in the
view (the per-dataset loop and the catalogue total) is pinned too. Needs the
same installs as test_malformed_body (the view's settings module), no MongoDB.

    DJANGO_SECRET_KEY=x python -m unittest beacon_api.test_dataset_scope_view
"""

import os
import unittest
from unittest import mock

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "beacon_project.settings_boolean")

import django  # noqa: E402

django.setup()

from django.core.cache import caches  # noqa: E402
from django.test import SimpleTestCase, override_settings  # noqa: E402
from rest_framework.test import APIRequestFactory  # noqa: E402

from beacon_api import views_boolean  # noqa: E402

LOCMEM = {
    alias: {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": f"scope-{alias}",
    }
    for alias in ("default", "throttle")
}


class _Ds:
    def __init__(self, id, variants):
        self.id = id
        self.name = id
        self.dataset_size = {"variants": variants}


CATALOGUE = [_Ds("H3A_V6_AFR", 1000), _Ds("TAINE_A", 20), _Ds("TAINE_B", 300)]


class _Qs:
    """Every filter matches one document, so exists is true everywhere."""

    def filter(self, **kwargs):
        return self

    def max_time_ms(self, ms):
        return self

    def first(self):
        return mock.Mock(allele_frequency=None)


@override_settings(CACHES=LOCMEM, ALLOWED_HOSTS=["testserver"])
class DatasetIdsScopeTheWholeAnswer(SimpleTestCase):
    def setUp(self):
        for alias in LOCMEM:
            caches[alias].clear()
        dataset = mock.patch.object(views_boolean, "Dataset")
        variant = mock.patch.object(views_boolean, "Variant")
        self.Dataset = dataset.start()
        self.Variant = variant.start()
        self.addCleanup(dataset.stop)
        self.addCleanup(variant.stop)
        self.Dataset.objects.all.return_value = CATALOGUE
        self.Dataset.objects.distinct.return_value = []
        self.Variant.objects.filter.return_value = _Qs()

    def get(self, query):
        request = APIRequestFactory().get("/api/g_variants", query)
        response = views_boolean.variant_query_boolean(request)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_a_locus_query_returns_result_sets_only_for_the_named_dataset(self):
        data = self.get({"referenceName": "1", "start": "100", "datasetIds": "TAINE_B"})
        ids = [rs["id"] for rs in data["response"]["resultSets"]]
        self.assertEqual(ids, ["TAINE_B"])

    def test_an_all_entries_query_counts_only_the_named_dataset(self):
        # No locus: the "all entries" path reports the catalogue's precomputed
        # sizes. Naming one dataset must not report the others' variants.
        data = self.get({"datasetIds": "TAINE_A"})
        self.assertEqual(data["responseSummary"]["numTotalResults"], 20)


if __name__ == "__main__":
    unittest.main()
