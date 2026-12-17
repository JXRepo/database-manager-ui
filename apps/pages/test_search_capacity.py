import cProfile
import weakref

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from unittest.mock import patch

from apps.dyn_api.metadata_compat import metadata_view
from .models import JSONData
from .views import _is_number_value


class SearchCapacityTests(TestCase):
    """
    Keep large JSON payloads out of accumulated search results
    """

    @classmethod
    def setUpTestData(cls):
        """
        Create matching records with a sizable field absent from list summaries
        """
        cls.viewer = User.objects.create_user(username="capacity_viewer")
        cls.owner = User.objects.create_user(username="capacity_owner")
        cls.records = []
        for index in range(8):
            cls.records.append(JSONData.objects.create(
                owner=cls.owner,
                access_type="all",
                data={
                    "identifier": f"capacity-{index}",
                    "title": f"Copper specimen {index}",
                    "creator": ["Ronak Shoghi"],
                    "date": "2026-09-19",
                    "software": "DAMASK solver",
                    "keywords": ["crystal", "plasticity"],
                    "phase": [{"grain_number": 75}],
                    "bulk_data": "large optional content " * 1000,
                },
            ))

    def setUp(self):
        """
        Authenticate the viewer for each real search request
        """
        self.client.force_login(self.viewer)

    def test_105_matches_do_not_add_one_database_query_per_object(self):
        """
        Keep database round trips bounded as the result set grows
        """
        extra = []
        for index in range(8, 105):
            extra.append(JSONData(
                owner=self.owner, access_type="all",
                data={**self.records[0].data, "identifier": f"capacity-{index}"},
            ))
        JSONData.objects.bulk_create(extra)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("search"), {"keyword": "copper specimen"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["result_count"], 105)
        self.assertLessEqual(len(queries), 10)

    def test_listing_and_common_filters_do_not_select_scientific_payloads(self):
        private = JSONData.objects.create(owner=self.owner, data={
            "Title": "Listing example", "Creator": ["Maria"],
            "Phase": [{"Phase name": "Gold", "measurements": list(range(4096))}],
            "Creator affiliation": "Metals Group", "software": "LAMMPS",
            "keywords": ["atomistic", "grain"], "stress": {"stress_11": list(range(8192))},
        })
        private.shared_users.add(self.viewer)
        for user, route, params in (
            (self.owner, "json_data_list", {"phase": "gold", "creator": "maria"}),
            (self.viewer, "share", {}),
            (self.viewer, "search", {"access": "shared_with_me"}),
            (self.viewer, "search", {"title": "listing", "creator": "Metals", "software": "lammps"}),
        ):
            with self.subTest(route=route, params=params):
                self.client.force_login(user)
                with CaptureQueriesContext(connection) as captured:
                    response = self.client.get(reverse(route), params)
                self.assertContains(response, "Listing example")
                if route != "share":
                    self.assertContains(response, "atomistic")
                self.assertFalse(any("hdf5_payload" in row["sql"] for row in captured))
        private.shared_users.clear()
        self.assertNotContains(self.client.get(reverse("search"), {"title": "listing"}), "Listing example")

    def test_stale_and_unusual_listing_metadata_use_the_original_without_crashing(self):
        unusual = JSONData.objects.create(owner=self.viewer, data={
            "identifier": "complex-fields", "creator": [{"name": ["Mila", "Joe"]}],
            "software": [{"name": 42}], "title": "Complex descriptions",
        })
        self.assertContains(self.client.get(reverse("json_data_list"), {"creator": "mila"}), "complex-fields")
        JSONData.objects.filter(pk=unusual.pk).update(data={
            "title": "New description", "identifier": "after-update", "keywords": ["x" * 14000],
        })
        response = self.client.get(reverse("search"), {"title": "new description"})
        self.assertContains(response, "after-update")
        self.assertContains(response, "x" * 14000)
        self.assertNotContains(response, "complex-fields")

    def test_keyword_lookup_uses_complete_short_text_and_reads_only_large_or_stale_records(self):
        from .object_hdf5 import decode_object

        small = JSONData.objects.create(owner=self.viewer, data={
            "identifier": "search-index-51", "title": "Mixed case", "notes": "Needle β-Cal",
            "input_path": "ignoredsecret", "extra": ["7.345", False],
            "phase": [{"phase_name": "FCC", "parameter": "needle"}],
            "stress": {"stress_11": [index / 100 for index in range(12000)]},
        })
        big = JSONData.objects.create(owner=self.viewer, data={
            "title": "Large notes", "description": "x" * 16000 + " needle",
        })
        newest = JSONData.objects.create(owner=self.viewer, data={"title": "Stale title"})
        JSONData.objects.filter(pk=newest.pk).update(data={"title": "New needle"})
        with patch("apps.pages.object_storage.decode_object", wraps=decode_object) as decode:
            response = self.client.get(reverse("search"), {"keyword": "NEEDLE", "access": "my_data"})
        self.assertEqual([row.pk for row in response.context["data_objects"]], [newest.pk, big.pk, small.pk])
        self.assertEqual(decode.call_count, 2)
        self.assertNotIn("ignoredsecret", str(small.collection_summary["listing"]))
        for term, expected in (("β-cal", [small.pk]), ("ignoredsecret", []),
                               ("7.345", []), ("stale", []), ("1.21", [])):
            response = self.client.get(reverse("search"), {"keyword": term, "access": "my_data"})
            self.assertEqual([row.pk for row in response.context["data_objects"]], expected)

    def test_cached_keywords_use_current_uploader_and_active_grants(self):
        record = JSONData.objects.create(owner=self.owner, data={"title": "Metal point"})
        record.shared_users.add(self.viewer)
        User.objects.filter(pk=self.owner.pk).update(username="RenamedOwner")
        for term, count in (("RenamedOwner shared", 1), ("capacity_owner", 0)):
            response = self.client.get(reverse("search"), {"keyword": term})
            self.assertEqual(response.context["result_count"], count)
        record.shared_users.remove(self.viewer)
        self.assertEqual(self.client.get(reverse("search"), {"keyword": "RenamedOwner shared"}).context["result_count"], 0)

    def test_private_searches_keep_permissions_and_badges_with_bounded_queries(self):
        """
        Preserve private access and current sharing labels without per row lookups
        """
        own = JSONData.objects.create(owner=self.viewer, data={"title": "Copper owned"})
        received = JSONData.objects.create(owner=self.owner, data={"title": "Copper received"})
        hidden = JSONData.objects.create(owner=self.owner, data={"title": "Copper hidden"})
        own.shared_users.add(self.owner)
        received.shared_users.add(self.viewer, self.owner)
        hidden.shared_users.add(self.owner)
        public_ids = {obj.pk for obj in self.records}
        for scope, expected in (
            ("", public_ids | {own.pk, received.pk}),
            ("public", public_ids),
            ("my_data", {own.pk}),
            ("my_private", {own.pk}),
            ("shared_with_me", {received.pk}),
        ):
            with self.subTest(scope=scope):
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(reverse("search"), {"keyword": "copper", "access": scope})
                results = response.context["data_objects"]
                self.assertEqual({obj.pk for obj in results}, expected)
                self.assertEqual(len(results), len(expected))
                for obj in results:
                    access = next(field for field in obj.summary_fields if field["label"] == "Access")
                    self.assertEqual(access["badges"], ["Public"] if obj.pk in public_ids else ["Private", "Shared"])
                self.assertLessEqual(len(queries), 10)
        received.shared_users.remove(self.viewer)
        own.shared_users.clear()
        response = self.client.get(reverse("search"), {"keyword": "copper"})
        self.assertEqual({obj.pk for obj in response.context["data_objects"]}, public_ids | {own.pk})
        result = next(obj for obj in response.context["data_objects"] if obj.pk == own.pk)
        access = next(field for field in result.summary_fields if field["label"] == "Access")
        self.assertEqual(access["badges"], ["Private"])

    def test_keyword_search_normalizes_each_object_at_most_once(self):
        """
        Reuse recognized metadata between filtering and summary rendering
        """
        with cProfile.Profile() as profile:
            response = self.client.get(reverse("search"), {"keyword": "copper specimen"})
        self.assertEqual(response.context["result_count"], 8)
        calls = sum(entry.callcount for entry in profile.getstats() if entry.code == metadata_view.__code__)
        self.assertLessEqual(calls, 8)

    def test_keyword_search_does_not_classify_every_plain_curve_number(self):
        """
        Avoid expensive numeric type dispatch for every sample in keyword searches
        """
        obj = self.records[0]
        obj.data["stress"] = {"stress_11": [index / 100 for index in range(4096)]}
        obj.save(update_fields=["data"])
        with cProfile.Profile() as profile:
            response = self.client.get(reverse("search"), {"keyword": "copper specimen"})
        self.assertEqual(response.context["result_count"], 8)
        calls = sum(entry.callcount for entry in profile.getstats() if entry.code == _is_number_value.__code__)
        self.assertLess(calls, 1000)
        self.assertEqual(JSONData.objects.get(pk=obj.pk).data, obj.data)

    def test_unmatched_payloads_are_released_during_the_scan(self):
        """
        Avoid retaining the original payloads of every nonmatch during a scan
        """
        loaded = []
        peak_loaded = 0

        # A deferred field access inside post_init would issue another query.
        # Track the raw dictionaries at the decoder, before annotation or model setup.
        from .object_storage import decode_object

        class TrackedData(dict):
            pass

        def observe_payload(image):
            nonlocal peak_loaded
            data = TrackedData(decode_object(image))
            self.assertIn("bulk_data", data)
            loaded.append(weakref.ref(data))
            peak_loaded = max(peak_loaded, sum(reference() is not None for reference in loaded))
            return data

        with patch("apps.pages.object_storage.decode_object", new=observe_payload):
            response = self.client.get(reverse("search"), {"keyword": "nonexistent"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["result_count"], 0)
        self.assertEqual(len(loaded), 8)
        self.assertLessEqual(peak_loaded, 2)
        self.assertFalse(any(reference() is not None for reference in loaded))

    def test_results_keep_summaries_without_retaining_raw_json(self):
        """
        Preserve filtering and rendered metadata while releasing large fields
        """
        response = self.client.get(reverse("search"), {
            "keyword": "SPECIMEN copper",
            "creator": "SHOGHI ronak",
            "software": "solver damask",
            "access": "public",
            "condition_field": "grain_count",
            "condition_operator": "gte",
            "condition_value": "50",
        })

        self.assertEqual(response.status_code, 200)
        results = response.context["data_objects"]
        self.assertEqual(response.context["result_count"], 8)
        self.assertEqual([obj.pk for obj in results], [obj.pk for obj in reversed(self.records)])
        for obj in results:
            with self.subTest(identifier=obj.data.get("identifier")):
                self.assertNotIn("bulk_data", list(obj.data))
                self.assertContains(response, obj.data["identifier"])
                self.assertContains(response, obj.search_display_name)
                self.assertContains(response, reverse("json_data_detail", args=[obj.pk]))
        for text in ("Ronak Shoghi", "2026-09-19", "DAMASK solver", "crystal", "plasticity", "Public"):
            self.assertContains(response, text)

        stored = JSONData.objects.get(pk=self.records[0].pk)
        self.assertEqual(stored.data, self.records[0].data)
