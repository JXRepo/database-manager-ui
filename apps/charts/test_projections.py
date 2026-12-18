"""Exercise fast statistical reads through the same scopes as the object list"""

import copy
from io import StringIO
from unittest.mock import patch
from weakref import ref

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.pages.models import JSONData
from apps.pages.object_storage import decode_object

from .analytics import ChartTotals, distribution, summarize_object
from .projections import unpack_summary
from .selection import ChartSelection


class ChartProjectionTests(TestCase):
    def setUp(self):
        self.viewer = User.objects.create_user("reader")
        self.other = User.objects.create_user("contributor")
        self.client.force_login(self.viewer)
        self.url = reverse("charts")

    def record(self, name, *, owner=None, public=True, **changes):
        data = {
            "identifier": name, "title": f"Simulation {name}",
            "phase": [{"phase_name": "Copper (synthetic reference)", "orientation": {"grain_number": 8}}],
            "mechanical_BC": [{"loading_type": "force", "loading_mode": "static"}],
            "software": "Abaqus CAE", "global_temperature": 300, "units": {"Temperature": "K"},
            "stress": {"stress_11": [0, 3]}, "total_strain": {"strain_11": [0, 0.1]}, **changes,
        }
        return JSONData(owner=owner or self.viewer, access_type="all" if public else "c", data=data)

    def test_summary_reads_do_not_fetch_the_source_or_its_arrays(self):
        values = list(range(3600))
        JSONData.objects.bulk_create([self.record(str(i), stress={"stress_11": values}) for i in range(24)])
        with patch("apps.pages.object_storage.decode_object", wraps=decode_object) as decode:
            with CaptureQueriesContext(connection) as queries:
                page = self.client.get(self.url)
            reads = [q["sql"] for q in queries if "pages_jsondata" in q["sql"]]
            self.assertEqual(page.context["matching_count"], 24)
            for params in ({"show": "objects"}, {"show": "objects", "phase": "Copper", "page": 2}):
                response = self.client.get(self.url, params)
                self.assertEqual(response.context["total_objects"], 24)
                self.assertEqual(len(response.context["objects_page"]), 10)
                self.assertContains(response, "Copper (synthetic reference)")
                self.assertContains(response, "Abaqus CAE")
                self.assertContains(response, "2–3,600 points")
            self.assertEqual(decode.call_count, 0)
        self.assertTrue(reads)
        self.assertTrue(all('"hdf5_payload"' not in sql and '"collection_summary"' not in sql for sql in reads))

    def test_many_identical_runs_share_counts_without_losing_phase_observations(self):
        records = []
        for i, temp in enumerate([20] * 9 + [88] * 3 + [300] * 2 + [310]):
            obj = self.record(str(i), global_temperature=temp, units={"Temperature": "F"},
                              phase=[{"phase_name": "A", "orientation": {"grain_count": temp}},
                                     {"phase_name": "a", "orientation": {"grain_count": 20}},
                                     {"phase_name": "B", "orientation": {"grain_count": 20}}])
            records.append(obj)
        JSONData.objects.bulk_create(records)
        context = self.client.get(self.url).context
        raw = ChartTotals()
        for obj in records:
            raw.add(summarize_object(obj), 1)
        for actual in context["primary_distributions"]:
            expected = distribution(raw, actual["key"])
            for key in ("minimum", "maximum", "median", "object_count", "observation_count", "excluded_objects"):
                self.assertEqual(actual[key], expected[key])
            for key in ("values", "count", "object_count", "q1", "q3"):
                self.assertEqual(actual["box"][key], expected["box"][key])
            self.assertEqual(len(actual["bins"]), len(expected["bins"]))
            for got, want in zip(actual["bins"], expected["bins"]):
                for key in ("count", "object_count", "low", "high", "inclusive"):
                    self.assertEqual(got[key], want[key])
        self.assertEqual(context["primary_distributions"][1]["observation_count"], 45)
        self.assertEqual(context["phase_category"]["available"], 15)
        self.assertEqual([row["count"] for row in context["phase_category"]["rows"]], [15, 15])
        self.assertEqual(context["loading_matrix"]["pairs"][0]["count"], 15)

    def test_large_curve_summaries_have_no_samples_names_or_access_identifiers(self):
        obj = self.record("one", stress={"stress_11": list(range(17000))}, description="private notes")
        obj.save()
        another = self.record("two", owner=self.other, public=False,
                              stress={"stress_11": list(reversed(range(17000)))})
        another.save()
        self.assertTrue(obj.chart_summary)
        self.assertLess(len(obj.chart_summary), 1500)
        self.assertEqual(obj.chart_summary, another.chart_summary)
        self.assertIn("chart_summary", JSONData.objects.get(pk=obj.pk).get_deferred_fields())

    def test_unfiltered_list_pages_only_read_visible_rows_and_do_not_build_plots(self):
        JSONData.objects.bulk_create([self.record(str(i)) for i in range(23)])
        with patch("apps.charts.views.distribution", side_effect=AssertionError("built a hidden chart")):
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(self.url, {"show": "objects", "page": 2})
        self.assertEqual([row["identifier"] for row in response.context["objects_page"]],
                         [str(i) for i in range(12, 2, -1)])
        readings = [q["sql"].upper() for q in queries if "chart_summary" in q["sql"]]
        self.assertEqual(len(readings), 1)
        self.assertIn("LIMIT 10", readings[0])

    def test_many_distinct_runs_release_decoded_profiles_during_aggregation(self):
        class Tracked(dict):
            pass

        recent = []

        def watch(payload):
            summary = Tracked(unpack_summary(payload))
            if len(recent) >= 20:
                self.assertIsNone(recent.pop(0)(), "The overview retained a decoded profile for each run")
            recent.append(ref(summary))
            return summary

        JSONData.objects.bulk_create([self.record(str(i), global_temperature=300 + i) for i in range(120)])
        with patch("apps.charts.selection.unpack_summary", side_effect=watch):
            response = self.client.get(self.url)
        self.assertEqual(len(recent), 20)
        self.assertEqual(response.context["matching_count"], 120)
        self.assertEqual(response.context["distributions"][0]["median"], "359.5")

    def test_numeric_bins_separate_observations_and_objects_with_duplicate_phase_values(self):
        rows = []
        samples = [[1, 1, 2, 20], [1, 3, 10], [4, 4], [], [4], [3, 7, 9], [10, 20, 1, 1]]
        for i, counts in enumerate(samples * 4):
            rows.append(self.record(str(i), phase=[{"orientation": {"grain_number": value}} for value in counts]))
        JSONData.objects.bulk_create(rows)
        grains = self.client.get(self.url).context["distributions"][1]
        self.assertEqual(grains["object_count"], 24)
        self.assertEqual(grains["observation_count"], sum(map(len, samples)) * 4)
        for row in [*grains["bins"], grains["box"]]:
            low, high = map(float, [row["low"], row["high"]])
            counts = [sum(low <= x <= high if row["inclusive"] else low <= x < high for x in group)
                      for group in samples]
            self.assertEqual(row["count"], 4 * sum(counts))
            self.assertEqual(row["object_count"], 4 * sum(v > 0 for v in counts))

    def test_high_cardinality_filtered_pages_keep_exact_order_and_visibility(self):
        rows = [self.record(str(i), global_temperature=350 + i, public=i % 3 != 0,
                            stress={"stress_11": [i]} if i % 2 == 0 else {}) for i in range(1403)]
        JSONData.objects.bulk_create(rows)
        expected = [str(i) for i in reversed(range(len(rows))) if i % 3 != 0 and i % 2 == 0]
        selection = ChartSelection(JSONData.objects.filter(access_type="all"), lambda row: "11" in row["curve_components"])
        self.assertLessEqual(len(selection.selected or ()), 400)
        for page in [1, 3, 47]:
            response = self.client.get(self.url, {"show": "objects", "pair": "11", "page": page})
            self.assertEqual(response.context["total_objects"], len(expected))
            self.assertEqual([r["identifier"] for r in response.context["objects_page"]],
                             expected[10 * (page - 1):10 * page])

    def test_partial_backfill_keeps_the_newest_spelling_and_the_same_selection(self):
        rows = [self.record(str(i), software=label) for i, label in enumerate(["solver", "Solver", "other"])]
        JSONData.objects.bulk_create(rows)
        JSONData._base_manager.filter(pk__in=[rows[0].pk, rows[2].pk]).update(chart_summary=None)
        for prepared in (False, True):
            with self.subTest(prepared=prepared):
                if prepared:
                    call_command("backfill_chart_summaries", "--all", stdout=StringIO())
                page = self.client.get(self.url)
                self.assertEqual(page.context["software_category"]["rows"][0]["label"], "Solver")
                listing = self.client.get(self.url, {"show": "objects", "software": "SOLVER"})
                self.assertEqual([r["identifier"] for r in listing.context["objects_page"]], ["1", "0"])

    def test_updates_and_visibility_changes_never_reuse_an_old_scope(self):
        own, other = self.record("own"), self.record("other", owner=self.other, public=False, software="Private")
        JSONData.objects.bulk_create([own, other])
        other.shared_users.add(self.viewer)
        def software(**params):
            return {r["label"] for r in self.client.get(self.url, params).context["software_category"]["rows"]}
        with patch("apps.pages.object_storage.decode_object", side_effect=AssertionError("read an image")):
            self.assertEqual(software(), {"Abaqus"})
            JSONData.objects.filter(pk=other.pk).update(access_type="all")
            JSONData.objects.filter(pk=own.pk).update(access_type="c")
            self.assertEqual(software(), {"Private"})
            self.assertEqual(software(scope="mine"), set())
            self.assertEqual(software(scope="mine", include_private=1), {"Abaqus"})
            other.data["software"] = "Changed"
            other.save(update_fields=["data"])
            self.assertEqual(software(), {"Changed"})
            other.data["software"] = "Batched"
            JSONData.objects.bulk_update([other], ["data"])
            self.assertEqual(software(), {"Batched"})
            edited = copy.deepcopy(other.data)
            edited["software"] = "Direct"
            JSONData.objects.filter(pk=other.pk).update(data=edited)
            self.assertEqual(software(), {"Direct"})
            other.delete()
            self.assertEqual(software(), set())

    def test_missing_summaries_support_bounded_backfill_and_legacy_storage(self):
        rows = [self.record(str(i)) for i in range(3)]
        JSONData.objects.bulk_create(rows)
        JSONData._base_manager.filter(pk=rows[0].pk).update(chart_summary=None)
        JSONData._base_manager.filter(pk=rows[1].pk).update(
            chart_summary=None, data=rows[1].data, hdf5_payload=None, source_json_digest=None, source_json_bytes=None,
        )
        with patch("apps.pages.object_storage.decode_object", wraps=decode_object) as decode:
            response = self.client.get(self.url)
            self.assertEqual(response.context["total_objects"], 3)
            self.assertEqual(response.context["matching_count"], 3)
            self.assertEqual(decode.call_count, 1)
        pending = JSONData.objects.filter(chart_summary__isnull=True)
        self.assertEqual(pending.count(), 2)
        for args, count in [(("--limit", "1"), 1), (("--all",), 0), (("--all",), 0)]:
            call_command("backfill_chart_summaries", *args, stdout=StringIO())
            self.assertEqual(pending.count(), count)
        with patch("apps.pages.object_storage.decode_object", side_effect=AssertionError("read an image")):
            self.assertEqual(self.client.get(self.url).context["matching_count"], 3)
            self.assertContains(self.client.get(self.url, {"show": "objects"}), "Simulation 1")
        for obj in rows:
            self.assertEqual(JSONData.objects.get(pk=obj.pk).data, obj.data)
