"""Confirm overview numbers can be used to find exactly the contributing objects"""

from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.pages.models import JSONData

from .analytics import COMPONENTS
from .plots import axis_scale, bubble_plot, heatmap_plot


class DiscoveryTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("materials")
        self.other = User.objects.create_user("external")
        self.client.force_login(self.member)
        self.url = reverse("charts")

    def create(self, name, *, owner=None, private=False, **values):
        return JSONData.objects.create(
            owner=owner or self.member, access_type="c" if private else "all",
            data={"title": name, "identifier": name, "phase": [{"phase_name": "Copper"}],
                  "units": {"Temperature": "K", "Stress": "MPa", "Strain": 1},
                  "global_temperature": 300, **values},
        )

    def assert_list(self, url, expected):
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["show"], ["objects"])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["filter_errors"])
        self.assertEqual(response.context["total_objects"], len(expected))
        self.assertEqual({row["identifier"] for row in response.context["objects_page"]}, set(expected))
        return response

    def test_per_phase_coverage_counts_objects_with_a_pair_once_even_with_many_phases(self):
        for name in ("first", "second"):
            self.create(name, phase=[{"phase_name": "Copper"}, {"phase_name": "Copper (synthetic reference)"},
                                    {"phase_name": "Nickel"}],
                        stress={"stress_11": [1], "stress_33": [1]}, total_strain={"strain_11": [1], "strain_33": [1]})
        self.create("third", stress={"stress_33": [0]}, total_strain={"strain_11": [1]})
        self.create("no-phase", phase=[], stress={"stress_11": [1]}, total_strain={"strain_11": [1]})
        response = self.client.get(self.url)
        rows = response.context["phase_category"]["rows"]
        self.assertEqual([(r["count"], r["matched"]) for r in rows], [(3, 2), (2, 2)])
        self.assertEqual(response.context["matching_count"], 3)
        self.assert_list(rows[0]["all_url"], {"first", "second", "third"})
        self.assert_list(rows[0]["matched_url"], {"first", "second"})
        self.assert_list(rows[0]["unmatched_url"], {"third"})
        components = {row["key"]: row for row in response.context["pair_rows"]}
        self.assertEqual(components["11"]["count"], 3)
        self.assertEqual(components["33"]["count"], 2)
        self.assert_list(components["11"]["url"], {"first", "second", "no-phase"})
        self.assert_list(components["33"]["url"], {"first", "second"})
        self.assertNotContains(response, "No mechanical results")

    def test_different_lengths_and_supplied_versus_derived_pairs_remain_explicit(self):
        stress = {f"stress_{component}": [0, 1, 2] for component in COMPONENTS}
        total = {f"strain_{component}": [0, 1, 2] for component in COMPONENTS}
        self.create("derived", stress={**stress, "stress_23": [0, 1]}, total_strain=total)
        self.create("mixed", stress=stress, total_strain={"equivalent_strain": [0, .1, .2]})
        self.create("given", stress={"equivalent_stress": [0, 1]}, total_strain={"equivalent_strain": [0, .1]})
        self.create("explicit-empty", stress={**stress, "equivalent_stress": []}, total_strain=total)
        response = self.client.get(self.url)
        context = response.context
        components = {row["key"]: row for row in context["pair_rows"]}
        self.assertEqual(components["equivalent"]["count"], 3)
        self.assertEqual(components["equivalent"]["unequal"], 1)
        self.assertEqual(components["11"]["unequal"], 0)
        self.assertEqual(components["23"]["unequal"], 1)
        self.assert_list(components["equivalent"]["url"], {"given", "derived", "mixed"})
        self.assert_list(components["23"]["unequal_url"], {"derived"})
        self.assert_list(components["equivalent"]["unequal_url"], {"derived"})
        sources = {row["key"]: row for row in context["equivalent_rows"]}
        self.assertContains(response, "Both supplied (1)")
        self.assertContains(response, "Calculation needed (2)")
        self.assert_list(sources["supplied_pair"]["url"], {"given"})
        self.assert_list(sources["derived_pair"]["url"], {"derived", "mixed"})
        self.assertEqual(sum(r["count"] for r in sources.values()), 3)
        self.assertEqual(context["matching_count"], 4)

    def test_missing_pairs_have_one_reason_and_notes_may_overlap(self):
        self.create("unmapped", stress={"S11": [0, 1]}, total_strain={"E11": [0, .1]})
        self.create("bad", stress={"stress_11": ["?", 0]})
        self.create("empty", stress={"stress_11": []})
        self.create("stress", stress={"stress_11": [0, 1]})
        self.create("strain", total_strain={"strain_11": [0, 1]})
        self.create("different", stress={"stress_11": [1]}, total_strain={"strain_22": [1]})
        self.create("conflict", **{"Global Temperature": 400})
        self.create("ok", stress={"stress_11": [0, 1]}, total_strain={"strain_11": [0]}, units={})
        response = self.client.get(self.url)
        rows = response.context["gap_rows"]
        self.assertEqual({row["key"] for row in rows},
                         {"empty", "unmapped", "bad", "strain", "stress", "different", "conflict"})
        self.assertEqual(sum(row["count"] for row in rows), response.context["coverage_rows"][1]["count"])
        for row in rows:
            listing = self.assert_list(row["url"], {row["key"]})
            if row["key"] == "unmapped":
                self.assertContains(listing, "Unrecognized arrays")
                self.assertNotContains(listing, "No mechanical results")
        self.assertContains(response, "Unrecognized arrays")
        self.assertEqual(response.context["noted_objects"], 4)
        self.assert_list(response.context["coverage_rows"][0]["records_url"], {"ok"})

    def test_unrelated_conflicts_never_hide_a_unique_identifier(self):
        obj = self.create("original", Identifier="other")
        self.create("unambiguous", **{"Global Temperature": 400})
        self.assert_list(self.url + "?show=objects&note=conflicting_metadata",
                         {"unambiguous", f"Object {obj.pk}"})

    def test_pair_and_note_links_require_live_owner_scope_and_do_not_include_received_shares(self):
        fields = {"stress": {"stress_12": [0, 1]}, "total_strain": {"strain_12": [0, 1]}}
        own = self.create("mine", private=True, **fields)
        other = self.create("other", owner=self.other, private=True, **fields)
        other.shared_users.add(self.member)
        self.create("public", owner=self.other, **fields)
        response = self.client.get(self.url, {"scope": "mine", "include_private": "1"})
        component = next(r for r in response.context["pair_rows"] if r["key"] == "12")
        self.assertEqual(component["count"], 1)
        listing = self.assert_list(component["url"], {"mine"})
        self.assertEqual(parse_qs(urlsplit(listing.context["overview_url"]).query),
                         {"scope": ["mine"], "include_private": ["1"]})
        own.delete()
        self.assert_list(component["url"], set())
        self.assertEqual(self.client.get(self.url).context["total_objects"], 1)
        self.assertEqual(self.client.get(self.url, {"scope": "mine"}).context["total_objects"], 0)

    def test_new_navigation_never_silently_exposes_broader_matches(self):
        self.create("open", stress={"stress_11": [1]}, total_strain={"strain_11": [1]})
        for params in ({"pair": "00"}, {"pair": ""}, {"unequal": "all"}, {"unequal": ""},
                       {"gap": "all"}, {"loading_pair": "not json"},
                       {"loading_pair": r'["\ud800","mode"]'},
                       {"loading_pair": "[1,2]"}, {"loading_pair": '["force",""]'}, {"loading_pair": "[]"}):
            with self.subTest(params=params):
                response = self.client.get(self.url, {"show": "objects", **params})
                self.assertTrue(response.context["filter_errors"])
                self.assertEqual(response.context["total_objects"], 0)
                self.assertNotContains(response, "Simulation open")
        overview = self.client.get(self.url, {"pair": "11", "scope": "mine", "include_private": 1,
                                             "page": 3}, follow=True)
        self.assertEqual(overview.request["QUERY_STRING"], "scope=mine&include_private=1")

    def test_conditions_match_one_boundary_entry_and_preserve_temperature_endpoints(self):
        first = {"loading_type": "force", "loading_mode": "static"}
        self.create("paired", mechanical_BC=[first, dict(first), {"loading_type": "Force", "loading_mode": "STATIC"}])
        self.create("separate", mechanical_BC=[{"loading_type": "force"}, {"loading_mode": "static"}],
                    global_temperature=320)
        self.create("absent", global_temperature=None)
        response = self.client.get(self.url)
        row = response.context["loading_matrix"]["pairs"][0]
        self.assertEqual(row["count"], 1)
        self.assert_list(row["url"], {"paired"})
        self.assert_list(self.url + "?show=objects&loading_type=force&loading_mode=static", {"paired", "separate"})
        bins = response.context["primary_distributions"][0]["bins"]
        self.assert_list(bins[0]["records_url"], {"paired"})
        self.assert_list(bins[-1]["records_url"], {"separate"})

    def test_links_outside_plots_cover_grouped_names_and_distinct_objects_in_numeric_ranges(self):
        phase = {"phase_name": "Brass", "orientation": {"grain_number": 8, "texture_type": "Rolling"},
                 "constitutive_model": {"elastic_model_name": "Anisotropic"}}
        self.create("first", software="Abaqus CAE", phase=[phase, phase], discretization_count=512)
        self.create("second", software="abaqus", phase=[{"phase_name": "Copper"}])
        response = self.client.get(self.url)
        for key in ("texture", "elastic_model", "software"):
            row = response.context["categories"][key]["rows"][0]
            self.assertContains(response, row["records_url"].replace("&", "&amp;"))
            self.assert_list(row["records_url"], {"first", "second"} if key == "software" else {"first"})
        grain, cells = response.context["distributions"][1:]
        self.assertEqual(grain["bins"][0]["count"], 2)
        self.assertEqual(grain["bins"][0]["object_count"], 1)
        for distribution in (grain, cells):
            url = distribution["bins"][0]["records_url"]
            self.assertContains(response, url.replace("&", "&amp;"))
            self.assert_list(url, {"first"})

    def test_an_unrelated_unequal_series_never_counts_as_an_unequal_pair(self):
        self.create("same", stress={"stress_11": [1]}, total_strain={"strain_11": [1]},
                    plastic_strain={"plastic_strain_11": [1, 2]})
        self.create("different", stress={"stress_11": [1, 2]}, total_strain={"strain_11": [1]})
        response = self.client.get(self.url)
        row = response.context["pair_rows"][0]
        self.assertContains(response, "Different lengths")
        self.assertEqual((row["count"], row["unequal"]), (2, 1))
        page = self.assert_list(row["unequal_url"], {"different"})
        self.assertContains(page, "Different lengths")
        self.assert_list(row["url"], {"same", "different"})

    def test_refine_matching_objects_with_live_counts_and_keep_existing_conditions(self):
        pair = {"stress": {"stress_11": [1]}, "total_strain": {"strain_11": [.1]}}
        mixed = [{"phase_name": name} for name in ("Copper", "Nickel")]
        self.create("target", private=True, phase=mixed, **pair)
        self.create("warmer", private=True, phase=mixed, global_temperature=400, **pair)
        self.create("only-copper", **pair)
        self.create("no-match")
        self.create("only-nickel", phase=mixed[1:], **pair)
        self.create("hidden", private=True, owner=self.other, phase=mixed, **pair)
        page = self.assert_list(self.url + "?scope=mine&include_private=1&show=objects&phase=Copper",
                                {"target", "warmer", "only-copper", "no-match"})
        for key, expected in (("pair", {"target", "warmer", "only-copper"}),
                              ("phase", {"target", "warmer"}), ("temperature", {"target"})):
            self.assertContains(page, "Narrow these results")
            options = {group["key"]: group["options"] for group in page.context["refinements"]}
            option = options[key][0]
            self.assertEqual(option["count"], len(expected))
            self.assertContains(page, option["url"].replace("&", "&amp;"))
            page = self.assert_list(option["url"], expected)
        params = parse_qs(urlsplit(option["url"]).query)
        self.assertEqual(params["phase"], ["Copper", "Nickel"])
        self.assertEqual(params["pair"], ["11"])
        self.assertEqual(params["include_private"], ["1"])
        self.assertNotContains(page, "Narrow these results")

    def test_refine_by_gap_pair_length_or_output_without_losing_a_previous_condition(self):
        pair = {"stress": {"stress_11": [1]}, "total_strain": {"strain_11": [.1]}}
        self.create("complete", **pair)
        self.create("unequal", stress={"stress_11": [1, 2]}, total_strain={"strain_11": [.1]})
        self.create("supplied", stress={"equivalent_stress": [1]}, total_strain={"equivalent_strain": [.1]})
        self.create("stress-only", stress={"stress_11": [1]})
        self.create("unrecognized", stress={"S11": [1]})
        self.create("strain-only", total_strain={"strain_11": [.1]})
        self.create("other-phase", phase=[{"phase_name": "Nickel"}], **pair)
        page = self.client.get(self.url, {"show": "objects", "phase": "Copper"})
        groups = {group["key"]: group["options"] for group in page.context["refinements"]}
        for key, label, expected in (
            ("gap", "Unrecognized arrays", {"unrecognized"}),
            ("unequal", "11", {"unequal"}),
            ("equivalent", "Both equivalent series supplied", {"supplied"}),
            ("outputs", "Stress", {"complete", "unequal", "supplied", "stress-only"}),
        ):
            option = next(row for row in groups[key] if row["label"] == label)
            self.assertEqual(option["count"], len(expected))
            self.assert_list(option["url"], expected)

        page = self.client.get(self.url, {"show": "objects", "result": "stress"})
        groups = {group["key"]: group["options"] for group in page.context["refinements"]}
        option = next(row for row in groups["outputs"] if row["label"] == "Total strain")
        self.assertEqual(parse_qs(urlsplit(option["url"]).query)["result"], ["stress", "total_strain"])
        self.assert_list(option["url"], {"complete", "unequal", "supplied", "other-phase"})

    def test_empty_bookmark_labels_never_broaden_an_object_list(self):
        self.create("the-only-object")
        for key in ("phase", "software", "loading_type", "result", "note"):
            query = {"show": "objects", key: " "}
            response = self.client.get(self.url, query)
            self.assertTrue(response.context["filter_errors"])
            self.assertNotContains(response, "the-only-object")

    def test_exact_frequent_settings_count_objects_once_and_do_not_mix_nearby_temperatures(self):
        def phase(grains):
            return {"phase_name": "Copper", "orientation": {"grain_number": grains}}

        self.create("a", phase=[phase(1), phase(1), phase(8)], global_temperature=298)
        self.create("b", phase=[phase(1)], global_temperature=24.85, units={"Temperature": "C"})
        self.create("c", phase=[phase(8)], global_temperature=299)
        self.create("d", phase=[phase(343)], global_temperature=313)
        self.create("e", phase=[phase(8)], global_temperature=299)
        response = self.client.get(self.url)
        temperature, grains = response.context["primary_distributions"]
        self.assertEqual(temperature["bins"][0]["object_count"], 4)
        for item, expected in ((temperature, [("298", 2), ("299", 2)]), (grains, [("8", 3), ("1", 2)])):
            self.assertEqual([(r["label"], r["object_count"]) for r in item["frequent"]], expected)
        self.assertContains(response, "Frequent values")
        self.assert_list(temperature["frequent"][0]["records_url"], {"a", "b"})
        self.assert_list(grains["frequent"][0]["records_url"], {"a", "c", "e"})
        self.assert_list(grains["frequent"][1]["records_url"], {"a", "b"})

    def test_small_nonzero_shares_do_not_display_as_zero_or_complete_coverage(self):
        from .analytics import ChartTotals, summarize_data

        totals = ChartTotals()
        totals.add(summarize_data({"phase": "Rare"}), 1)
        totals.add(summarize_data({"phase": ["Rare", "Common"], "stress": {"stress_11": [0]},
                                   "total_strain": {"strain_11": [0]}}), 19999)
        with patch("apps.charts.views.ChartSelection") as selection:
            selection.return_value.stats = totals
            selection.return_value.total = selection.return_value.base_count = 20000
            response = self.client.get(self.url)
        self.assertContains(response, "&lt;0.1%")
        self.assertContains(response, "&gt;99.9%")
        self.assertContains(response, "19999 matched (&gt;99.9%")
        self.assertEqual(len(response.context["coverage_plot"]["slices"]), 2)

    def test_temperature_labels_are_compact_with_exact_bounds_for_long_conversions(self):
        for i in range(2, 11):
            self.create(f"run-{i}", global_temperature=i, units={"Temperature": "F"})
        item = self.client.get(self.url).context["primary_distributions"][0]
        self.assertLess(len(item["visible_median"]), 20)
        self.assertTrue(item["visible_median"].startswith("≈"))
        for bucket in item["bins"]:
            self.assertLess(len(bucket["visible_label"]), 42)
            self.assertGreater(len(bucket["label"]), 100)
            response = self.client.get(bucket["records_url"])
            self.assertEqual(response.context["total_objects"], bucket["object_count"])
        self.assertNotIn("≈", item["bins"][0]["records_url"])

    def test_converted_interval_edges_do_not_depend_on_float_underflow(self):
        self.create("zero", global_temperature=0)
        self.create("tiny", global_temperature="4e-324")
        item = self.client.get(self.url).context["primary_distributions"][0]
        self.assertEqual(item["object_count"], 2)
        self.assertEqual(Decimal(item["maximum"]), Decimal("4e-324"))
        self.assertEqual([bucket["count"] for bucket in item["bins"]], [1, 1])
        for bucket, name in zip(item["bins"], ("zero", "tiny")):
            self.assert_list(bucket["records_url"], {name})

    def test_numeric_text_does_not_merge_nearby_values_or_round_fractional_counts(self):
        baseline = 9007199254740993
        for index, suffix in enumerate(("01", "02")):
            count = str(baseline + index) + ".0"
            self.create(suffix, global_temperature=[f"298.000000000000000{suffix}"],
                        phase=[{"Orientation": [{"Grain Count": [count]}]}], discretization_count=count)
        self.create("fraction", global_temperature=None, discretization_count=f"{baseline}.1",
                    phase=[{"orientation": {"grain_count": f"{baseline}.2"}}])
        temperature, grains, cells = self.client.get(self.url).context["distributions"]
        self.assertEqual(temperature["minimum"], "298.00000000000000001")
        self.assertEqual(temperature["maximum"], "298.00000000000000002")
        for item in (grains, cells):
            self.assertEqual(Decimal(item["minimum"]), baseline)
            self.assertEqual(Decimal(item["maximum"]), baseline + 1)
        for item in (temperature, grains, cells):
            self.assertEqual(item["object_count"], 2)
            self.assertEqual(len(item["bins"]), 2)
            for bucket, suffix in zip(item["bins"], ("01", "02")):
                self.assert_list(bucket["records_url"], {suffix})

    def test_large_counts_fit_axes_and_single_loading_rows_do_not_fill_a_whole_card(self):
        scale = axis_scale([1500000], counts=True)
        self.assertTrue(all(len(tick["label"]) <= 5 for tick in scale["ticks"]))
        self.assertEqual(len(set(tick["label"] for tick in scale["ticks"])), len(scale["ticks"]))
        bubbles = bubble_plot([{"count": 2000000, "label": "Major"}, {"count": 250000, "label": "Minor"}])
        self.assertFalse(bubbles["rows"][1]["inside"])
        self.assertGreater(bubbles["rows"][1]["count_y"], bubbles["rows"][1]["y"] + bubbles["rows"][1]["radius"])
        matrix = {"types": [{"label": "force"}], "modes": [{"label": "static"}],
                  "pairs": [{"type": "force", "mode": "static", "count": 210000}]}
        cell = heatmap_plot(matrix)["cells"][0]
        self.assertLessEqual(cell["height"], 68)
        self.assertEqual(cell["count"], 210000)

    def test_heatmap_counts_are_readable_at_intermediate_shades(self):
        """Check the black or white count against the rounded color actually drawn"""
        target = {"type": "force", "mode": "static"}
        matrix = {"types": [{"label": "force"}], "modes": [{"label": "static"}, {"label": "other"}],
                  "pairs": [target, {"type": "force", "mode": "other", "count": 1000}]}
        for count in range(1001):
            target["count"] = count
            cell = heatmap_plot(matrix)["cells"][0]
            red, green, blue = bytes.fromhex(cell["color"][1:])
            luminance = sum(
                weight * ((value / 255 + .055) / 1.055) ** 2.4
                for value, weight in zip((red, green, blue), (.2126, .7152, .0722))
            )
            contrast = 1.05 / (luminance + .05) if cell["dark"] else (luminance + .05) / .05
            self.assertGreaterEqual(contrast, 4.5, (count, cell["color"]))

    def test_large_discrete_values_and_half_steps_keep_exact_visible_labels(self):
        baseline = 10 ** 50
        for i in [0, 1]:
            self.create(str(i), phase=[{"phase_name": "Copper", "orientation": {"grain_count": baseline + i}}])
        grains = self.client.get(self.url).context["distributions"][1]
        self.assertEqual(grains["visible_median"], f"{baseline}.5")
        self.assertEqual([Decimal(row["visible_label"]) for row in grains["bins"]], [baseline, baseline + 1])
        self.assertIn(f"{baseline}.5", grains["bins"][0]["label"])

    def test_integer_ranges_show_inclusive_counts_and_preserve_the_exact_decimal_link(self):
        for i in (64, 2744, 5366310):
            self.create(str(i), discretization_count=i)
        cells = self.client.get(self.url).context["distributions"][2]
        self.assertEqual([r["visible_label"] for r in cells["bins"]],
                         ["64–1,788,812", "1,788,813–3,577,561", "3,577,562–5,366,310"])
        first = cells["bins"][0]
        self.assertIn("1788812.666666", first["high"])
        page = self.assert_list(first["records_url"], {"64", "2744"})
        self.assertIn(first["visible_label"], page.context["active_filters"][0]["label"])
        last = cells["bins"][-1]
        self.assert_list(last["records_url"], {"5366310"})
        exact = self.assert_list(self.url + "?show=objects&range=discretization_count:64:2744:0", {"64"})
        self.assertIn("64–2,743", exact.context["active_filters"][0]["label"])

    def test_plastic_metadata_alone_does_not_explain_a_missing_total_strain_pair(self):
        self.create("other-field", plastic_strain={"plastic_strain_11": ["?"]})
        self.create("other-name", plastic_strain={"Ep11": [1]})
        self.create("only-plastic", plastic_strain={"plastic_strain_11": [1]})
        response = self.client.get(self.url)
        self.assertEqual({row["key"]: row["count"] for row in response.context["gap_rows"]}, {"empty": 3})
        results = self.assert_list(response.context["gap_rows"][0]["url"],
                                   {"other-field", "other-name", "only-plastic"})
        self.assertNotContains(results, "No mechanical results")
        self.assertContains(results, "Plastic strain only")

    def test_expanded_categories_and_finder_page_large_lists_without_discarding_any_objects(self):
        for i in range(83):
            self.create(f"run{i}", private=True, phase=[{"phase_name": f"Phase {i:03d}"}],
                        software=f"Solver {i:03d}",
                        mechanical_BC=[{"loading_type": f"Type {i:03d}", "loading_mode": f"Mode {i:03d}"}])
        self.create("hidden", owner=self.other, private=True, phase=[{"phase_name": "Secret phase"}])
        first = self.client.get(self.url, {"scope": "mine", "include_private": "1"})
        self.assertEqual(first.context["phase_count"], 83)
        self.assertNotContains(first, "Phase 082")
        self.assertNotContains(first, "Solver 082")
        self.assertNotContains(first, "Type 082")
        self.assertNotContains(first, "Secret phase")
        for key in ("phase_category", "software_category", "loading_matrix"):
            listing, plots = [], []
            category = first.context[key]
            for mode in ("finder", "more"):
                page = category[mode]
                while True:
                    self.assertLessEqual(len(page["rows"]), 24)
                    for row in page["rows"]:
                        if mode == "finder":
                            listing.append(row.get("label", row.get("type")))
                        else:
                            plots.append(row["label"])
                    if not page["next"]:
                        break
                    response = self.client.get(page["next"])
                    self.assertNotContains(response, "Secret phase")
                    self.assertTrue(response.context["include_private"])
                    self.assertEqual(response.context["total_objects"], 83)
                    page = response.context[key][mode]
                    self.assertTrue(page["previous"])
                    self.assertTrue(page["active"])
            self.assertEqual(len(set(listing)), 83)
            self.assertEqual(len(set(plots)), 79 if key == "loading_matrix" else 77)
            if key == "phase_category":
                self.assert_list(response.context[key]["finder"]["rows"][0]["all_url"], {"run0"})
