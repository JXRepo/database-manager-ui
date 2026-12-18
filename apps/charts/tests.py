import cProfile
import copy
import json
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.pages.models import JSONData
from .analytics import curve_summary, number
from .views import FILTER_KEYS, VIEW_KEYS


class ChartsTests(TestCase):
    """
    Verify statistical meaning, exact navigation and access boundaries
    """

    @classmethod
    def setUpTestData(cls):
        """
        Create independent owners without using application data
        """
        cls.viewer = User.objects.create_user(username="chart-viewer")
        cls.other = User.objects.create_user(username="chart-other")

    def setUp(self):
        """
        Authenticate the viewer for each isolated test
        """
        self.client.force_login(self.viewer)

    def create_object(self, identifier="example", owner=None, access="all", **changes):
        """
        Store a small fixture with independently known statistical values

        Parameters
        ----------
        identifier : str
            Supplied object identifier.
        owner : User, optional
            Record owner, defaulting to the viewer.
        access : str
            Stored access type.
        **changes : object
            Top-level metadata replacements.

        Returns
        -------
        JSONData
            Newly stored fixture.
        """
        data = {
            "identifier": identifier,
            "title": "Copper simulation",
            "software": "Abaqus CAE",
            "phase": [{
                "phase_name": "Copper",
                "constitutive_model": {
                    "elastic_model_name": "Anisotropic Elasticity",
                    "plastic_model_name": "Crystal Plasticity",
                },
                "orientation": {"grain_count": 343, "texture_type": "Goss"},
            }],
            "global_temperature": 298,
            "discretization_count": 2744,
            "mechanical_BC": [{"loading_type": "force", "loading_mode": "static"}],
            "units": {"Stress": "MPa", "Strain": 1, "Temperature": "K"},
            "stress": {"stress_33": [0, -100, -150]},
            "total_strain": {"strain_33": [0, -0.01, -0.02]},
            "plastic_strain": {"plastic_strain_33": [0, -0.005, -0.01]},
        }
        data.update(changes)
        return JSONData.objects.create(owner=owner or self.viewer, data=data, access_type=access)

    def statistics(self, **query):
        """
        Read scoped Charts statistics or a selection in the legacy object list

        Parameters
        ----------
        **query : str
            Scope values or conditions for a legacy object list.

        Returns
        -------
        HttpResponse
            Rendered statistics context.
        """
        response = self.get_statistics(reverse("charts"), query)
        self.assertEqual(response.status_code, 200)
        self.assertIn("distributions", response.context)
        return response

    def get_statistics(self, path, data=None):
        """
        Use the object list route for saved selection compatibility checks

        Parameters
        ----------
        path : str
            Local Charts URL.
        data : dict, optional
            Scope or selection parameters.

        Returns
        -------
        HttpResponse
            Scoped overview or legacy object list response.
        """
        parts = urlsplit(path)
        query = parse_qs(parts.query, keep_blank_values=True)
        query.update(data or {})
        if any(key in query for key in (*FILTER_KEYS, *VIEW_KEYS)):
            query.setdefault("show", "objects")
        return self.client.get(parts.path, query)

    def test_figure_scope_and_statistics(self):
        """Only plotted statistics leave the server for the local figure editor"""
        self.create_object(identifier="unpublished-identifier", title="Never in a figure")
        self.create_object(identifier="second", global_temperature=305, stress={}, phase=[
            {"phase_name": "Copper", "orientation": {"grain_count": 342}},
            {"phase_name": "Nickel", "orientation": {"grain_count": 344}},
        ])
        self.create_object(identifier="own", access="c", software="Embargoed")
        received = self.create_object(identifier="other", owner=self.other, access="c", software="Received")
        received.shared_users.add(self.viewer)
        response = self.statistics()
        figures = response.context["chart_figures"]
        self.assertEqual(set(figures), {"phase", "results", "models", "loading", "temperature",
                                        "grain_count", "texture", "software"})
        self.assertEqual(figures["phase"]["rows"][0], {"label": "Copper", "count": 2, "matched": 1})
        self.assertEqual([row["count"] for row in figures["results"]["rows"]], [1, 1])
        self.assertEqual(figures["loading"]["counts"], [[2]])
        self.assertEqual(figures["grain_count"]["values"], ["342", "342.50", "343", "343.50", "344"])
        self.assertEqual(figures["grain_count"]["observations"], 3)
        self.assertEqual(figures["grain_count"]["objects"], 2)
        self.assertEqual([row["inclusive"] for row in figures["temperature"]["bins"]], [False, True])
        for forbidden in ("Never in a figure", "unpublished-identifier", "url", "Received", "Embargoed"):
            self.assertNotIn(forbidden, json.dumps(figures))
        mine = self.statistics(scope="mine", include_private="1").context["chart_figures"]
        self.assertIn("Embargoed", json.dumps(mine))
        self.assertNotIn("Received", json.dumps(mine))
        listing = self.client.get(reverse("charts"), {"show": "objects"})
        self.assertNotContains(listing, 'id="chart-figures"')

    def test_figure_categories_preserve_window_and_escape_supplied_labels(self):
        """More categories exports the current slice without silently adding later pages"""
        for index in range(34):
            self.create_object(identifier=str(index), software=f"App {index:02d} </script><img src=x>")
        response = self.statistics(panel="more-software", part="2")
        figures = response.context["chart_figures"]
        self.assertEqual(len(figures["software"]["rows"]), 6)
        more = figures["more-software"]
        self.assertEqual(len(more["rows"]), 4)
        self.assertTrue(more["rows"][0]["label"].startswith("App 30"))
        self.assertEqual(more["categories"], 34)
        self.assertNotContains(response, "</script><img src=x>")

    def test_dashboard_prioritizes_eight_charts_without_a_filter_form(self):
        """
        The default page presents the dataset directly instead of a search form
        """
        self.create_object()
        response = self.statistics()
        self.assertEqual(response.context["software_count"], 1)
        self.assertEqual(len(response.context["output_plot"]["rows"]), 3)
        self.assertEqual([item["key"] for item in response.context["primary_distributions"]],
                         ["temperature", "grain_count"])
        for key in ("phase", "results", "models", "loading", "temperature", "grain_count", "texture", "software"):
            self.assertContains(response, f'data-statistic="{key}"', count=1)
        self.assertNotContains(response, 'data-statistic="outputs"')
        for style in ("lollipop", "donut", "bar", "heatmap", "histogram", "box", "bubble", "column"):
            self.assertContains(response, f"charts-{style}-svg")
        self.assertNotContains(response, 'id="charts-filter-form"')
        self.assertNotContains(response, "Apply filters")
        self.assertNotContains(response, "More filters")
        self.assertNotContains(response, "Chart category")
        self.assertNotContains(response, 'aria-label="Selected statistics"')
        self.assertNotContains(response, "Additional statistics")
        self.assertNotContains(response, "Source records")
        self.assertNotContains(response, 'class="charts-records"')
        self.assertNotContains(response, "Data table")
        self.assertNotContains(response, 'class="charts-more-categories"')

    def test_dashboard_clears_retired_chart_conditions_in_old_urls(self):
        """
        Old chart selections cannot leave hidden filters on the scoped overview
        """
        self.create_object("copper")
        self.create_object("nickel", phase=[{"phase_name": "Nickel"}], software="Other solver")
        self.create_object("own-private", access="c")
        shared = self.create_object("received-private", owner=self.other, access="c")
        shared.shared_users.add(self.viewer)
        for scope, private, total in (("public", "0", 2), ("mine", "0", 2), ("mine", "1", 3)):
            with self.subTest(scope=scope, include_private=private):
                response = self.client.get(reverse("charts"), {
                    "scope": scope, "include_private": private,
                    "plastic_model": "Crystal Plasticity", "elastic_model": "Anisotropic Elasticity",
                    "coverage": "matching", "range": "temperature:298:298:1",
                    "phase": ["Copper", "Nickel"], "page": "4",
                }, follow=True)
                self.assertTrue(response.redirect_chain)
                self.assertEqual(response.context["total_objects"], total)
                self.assertNotContains(response, 'aria-label="Selected statistics"')
                self.assertNotContains(response, 'class="charts-filter"')
                self.assertNotIn("phase", parse_qs(urlsplit(response.redirect_chain[-1][0]).query))
                self.assertNotIn("range", parse_qs(urlsplit(response.redirect_chain[-1][0]).query))
                self.assertNotIn("page", parse_qs(urlsplit(response.redirect_chain[-1][0]).query))
                self.assertNotContains(response, "received-private")

    def test_retired_chart_conditions_do_not_repair_invalid_private_scope(self):
        """
        Clearing obsolete conditions preserves repeated or invalid scope choices
        """
        self.create_object("private", access="c")
        for private in (["1", "0"], "yes"):
            with self.subTest(include_private=private):
                response = self.client.get(reverse("charts"), {
                    "scope": "mine", "include_private": private, "phase": "Copper",
                }, follow=True)
                self.assertTrue(response.context["filter_errors"])
                self.assertEqual(response.context["total_objects"], 0)

    def test_model_families_count_objects_without_combining_their_proportions(self):
        """
        Model rows retain family identity and exact links across overlapping phases
        """
        wanted = self.create_object("overlapping-models", phase=[
            {"phase_name": "Copper", "constitutive_model": {"elastic_model_name": "Model A", "plastic_model_name": "Model A"}},
            {"phase_name": "Nickel", "constitutive_model": {"elastic_model_name": "model a", "plastic_model_name": "Model B"}},
        ])
        self.create_object("elastic-only", phase=[{"phase_name": "Steel", "constitutive_model": {"elastic_model_name": "Model A"}}])
        self.create_object("unnamed", phase=[])
        self.create_object("private-model", access="c")
        response = self.statistics()
        category = response.context["model_category"]
        self.assertEqual(category["available"], 2)
        self.assertEqual({row["label"]: row["count"] for row in category["rows"]},
                         {"Model A (Elastic)": 2, "Model A (Plastic)": 1, "Model B (Plastic)": 1})
        self.assertEqual(["".join(row["label_lines"]) for row in response.context["model_plot"]["rows"]],
                         ["Model A", "Model A", "Model B"])
        for row in category["rows"]:
            linked = self.get_statistics(row["url"])
            self.assertEqual(linked.context["total_objects"], row["count"])
            self.assertAlmostEqual(row["percent"], row["count"] * 100 / 3, places=1)
            self.assertIn(wanted.pk, [record["id"] for record in linked.context["objects_page"]])

    def test_model_chart_groups_families_in_the_initial_and_expanded_rows(self):
        """
        Keep both families visible even when one has more reported model names
        """
        for index in range(4):
            self.create_object(f"models-{index}", phase=[{
                "phase_name": "Copper",
                "constitutive_model": {
                    "elastic_model_name": f"Elastic model {index + 1}",
                    "plastic_model_name": "Common plastic model",
                },
            }])
        response = self.statistics()
        self.assertEqual([row["label"] for row in response.context["model_plot"]["rows"]],
                         ["Elastic model 1 (Elastic)", "Elastic model 2 (Elastic)",
                          "Elastic model 3 (Elastic)", "Common plastic model (Plastic)"])
        category = response.context["model_category"]
        self.assertEqual([row["label"] for row in category["more_plot"]["rows"]],
                         ["Elastic model 4 (Elastic)"])
        self.assertEqual([row["count"] for row in category["rows"]], [1, 1, 1, 1, 4])
        self.assertEqual(category["available"], 4)

    def test_no_plasticity_marker_is_not_counted_as_a_constitutive_model(self):
        """
        Exclude the reference fixture marker while retaining its data and bookmarks
        """
        marker = "No plasticity in this elastic reference"
        obj = self.create_object(phase=[{"constitutive_model": {"plastic_model_name": marker}}])
        original = copy.deepcopy(obj.data)
        response = self.statistics()
        self.assertEqual(response.context["total_objects"], 1)
        self.assertEqual(response.context["categories"]["plastic_model"]["available"], 0)
        self.assertEqual(response.context["model_category"]["available"], 0)
        self.assertEqual(response.context["model_category"]["rows"], [])
        self.assertContains(response, "No constitutive models reported")

        self.create_object("private-marker", owner=self.other, access="c",
                           phase=[{"constitutive_model": {"plastic_model_name": marker}}])
        selected = self.statistics(plastic_model=marker)
        self.assertEqual([row["id"] for row in selected.context["objects_page"]], [obj.pk])
        self.assertContains(self.client.get(reverse("json_data_detail", args=[obj.pk])), marker)
        self.assertEqual(self.client.get(reverse("json_data_export", args=[obj.pk])).json(), original)
        obj.refresh_from_db()
        self.assertEqual(obj.data, original)

    def test_no_plasticity_marker_does_not_hide_real_models_in_other_phases(self):
        """
        Count real models once while ignoring repeated absence descriptions
        """
        self.create_object(phase=[
            {"constitutive_model": {
                "elastic_model_name": "Isotropic linear elasticity",
                "plastic_model_name": " NO PLASTICITY IN THIS ELASTIC REFERENCE ",
            }},
            {"constitutive_model": {"plastic_model_name": "Crystal plasticity"}},
            {"constitutive_model": {"plastic_model_name": "crystal plasticity"}},
        ])
        response = self.statistics()
        self.assertEqual({row["label"]: row["count"] for row in response.context["model_category"]["rows"]},
                         {"Isotropic linear elasticity (Elastic)": 1, "Crystal plasticity (Plastic)": 1})
        self.assertEqual(response.context["model_category"]["available"], 1)
        self.assertEqual(response.context["categories"]["plastic_model"]["available"], 1)

    def test_loading_heatmap_pairs_within_boundary_entries_and_deduplicates_objects(self):
        """
        Separate boundary entries cannot create unreported loading combinations
        """
        separate = self.create_object("separate-entries", access="c", mechanical_BC=[
            {"loading_type": "force", "loading_mode": "cyclic"},
            {"loading_type": "displacement", "loading_mode": "static"},
            {"loading_type": "Force", "loading_mode": "CYCLIC"},
        ])
        self.create_object("one-entry", mechanical_BC=[{"loading_type": "force", "loading_mode": "static"}])
        self.create_object("no-mode", mechanical_BC=[{"loading_type": "force"}], thermal_BC=[{"loading_mode": "static"}])
        self.create_object("unpaired-labels", mechanical_BC=[{"loading_type": "force"}, {"loading_mode": "static"}])
        shared = self.create_object("received-share", owner=self.other, access="c")
        shared.shared_users.add(self.viewer)
        response = self.statistics(scope="mine", include_private="1", loading_type="force")
        matrix = response.context["loading_matrix"]
        self.assertEqual((matrix["available"], matrix["missing"]), (2, 2))
        counts = {(row["type"].casefold(), row["mode"].casefold()): row["count"] for row in matrix["pairs"]}
        self.assertEqual(counts, {("force", "cyclic"): 1, ("force", "static"): 1,
                                 ("displacement", "static"): 1})
        cells = {(cell["type"].casefold(), cell["mode"].casefold()): cell["count"]
                 for cell in response.context["loading_plot"]["cells"]}
        self.assertEqual(cells, {("force", "cyclic"): 1, ("force", "static"): 1,
                                ("displacement", "cyclic"): 0, ("displacement", "static"): 1})
        for row in matrix["pairs"]:
            self.assertEqual(row["percent"], 25)
        bookmarked = self.statistics(scope="mine", include_private="1", loading_type="force", loading_mode="static")
        self.assertEqual(bookmarked.context["total_objects"], 3)
        separate.refresh_from_db()
        self.assertEqual(len(separate.data["mechanical_BC"]), 3)
        public = self.statistics()
        self.assertEqual(public.context["loading_matrix"]["available"], 1)
        self.assertEqual(len(public.context["loading_matrix"]["pairs"]), 1)

    def test_loading_heatmap_recognizes_wrapped_pairs_without_changing_json(self):
        """
        Recognized field spellings retain their boundary entry and original values
        """
        wrapped = self.create_object("wrapped-pair", mechanical_BC=[[
            {"Loading-Type": [[" Force "]], "Loading Mode": [[" Cyclic "]]},
        ], {"loading_type": "strain"}])
        source = copy.deepcopy(wrapped.data)
        self.create_object("alias-conflict", mechanical_BC=[
            {"loading_type": "force", "Loading Type": "displacement", "loading_mode": "static"},
        ])
        response = self.statistics()
        matrix = response.context["loading_matrix"]
        self.assertEqual((matrix["available"], matrix["missing"]), (1, 1))
        self.assertEqual([(row["type"], row["mode"], row["count"], row["percent"]) for row in matrix["pairs"]],
                         [("force", "cyclic", 1, 50)])
        self.assertEqual([row["label"] for row in matrix["types"]], ["force"])
        self.assertEqual([row["label"] for row in matrix["modes"]], ["cyclic"])
        wrapped.refresh_from_db()
        self.assertEqual(wrapped.data, source)

    def test_loading_heatmap_excludes_incomplete_or_nontext_pairs(self):
        """
        Missing labels and ambiguous functional arrays never form a loading pair
        """
        for index, conditions in enumerate([
            [{"loading_type": "force"}, {"loading_mode": "cyclic"}],
            [{"loading_type": "force", "loading_mode": " "}],
            [{"loading_type": ["force", "displacement"], "loading_mode": "static"}],
            [{"loading_type": "force", "loading_mode": {"name": "cyclic"}}],
            [{"loading_type": "force", "loading_mode": True}],
        ]):
            self.create_object(f"unusable-pair-{index}", mechanical_BC=conditions,
                               thermal_BC=[{"loading_type": "force", "loading_mode": "cyclic"}])
        response = self.statistics()
        matrix = response.context["loading_matrix"]
        self.assertEqual((matrix["available"], matrix["missing"]), (0, 5))
        self.assertEqual(matrix["pairs"], [])
        self.assertEqual(matrix["types"], [])
        self.assertEqual(matrix["modes"], [])
        self.assertEqual(response.context["loading_plot"]["cells"], [])

    def test_grain_box_uses_phase_quartiles_and_distinct_objects_for_navigation(self):
        """
        Exact interpolated quartiles count observations independently of linked objects
        """
        multi = self.create_object("three-phases", phase=[{"phase_name": "Copper", "orientation": {"grain_count": value}}
                                                        for value in (10, 20, 30)])
        self.create_object("large-phase", phase=[{"phase_name": "Nickel", "orientation": {"grain_count": 100}}])
        self.create_object("private-grains", access="c")
        response = self.statistics()
        grains = response.context["primary_distributions"][1]
        box = grains["box"]
        self.assertEqual(box["values"], [Decimal(value) for value in ("10", "17.5", "25", "47.5", "100")])
        self.assertEqual((box["count"], box["object_count"]), (2, 1))
        linked = self.get_statistics(box["url"])
        self.assertEqual([record["id"] for record in linked.context["objects_page"]], [multi.pk])
        self.assertEqual(grains["observation_count"], 4)
        self.assertEqual(sum(bucket["count"] for bucket in grains["bins"]), 4)
        self.assertNotContains(response, "Whiskers: min–max")
        self.assertContains(response, "4 phase observations: one grain number per phase")
        multi.refresh_from_db()
        self.assertEqual([phase["orientation"]["grain_count"] for phase in multi.data["phase"]], [10, 20, 30])

    def test_enlarged_quartile_detail_keeps_the_full_range_for_extreme_counts(self):
        """Show the middle range only when it would collapse at the full scale"""
        base = 10 ** 50
        self.create_object(phase=[
            {"phase_name": str(i), "orientation": {"grain_count": count}}
            for i, count in enumerate([base, base + 1, base + 2, base + 5, base * 2])
        ])
        response = self.statistics()
        plot = response.context["primary_distributions"][1]["box_plot"]
        self.assertAlmostEqual(plot["detail_fraction"], 0.25)
        self.assertLess(plot["width"], 0.01)
        self.assertGreater(plot["maximum_x"] - plot["minimum_x"], 150)
        self.assertContains(response, "Enlarged Q1 to Q3")
        spec = response.context["chart_figures"]["grain_count"]
        self.assertEqual(spec["detail_fraction"], 0.25)
        self.assertEqual(Decimal(spec["values"][-1]), base * 2)

    def test_equal_quartiles_do_not_suggest_a_nonzero_spread(self):
        self.create_object(phase=[
            {"phase_name": str(i), "orientation": {"grain_count": count}}
            for i, count in enumerate([50, 50, 50, 50, 5000])
        ])
        response = self.statistics()
        self.assertIsNone(response.context["chart_figures"]["grain_count"]["detail_fraction"])
        self.assertNotContains(response, "Enlarged Q1 to Q3")

    def test_grain_box_preserves_large_neighbors_and_constant_observations(self):
        """
        Box summaries retain fractional precision and never fabricate interval observations
        """
        base = 10 ** 50
        first = self.create_object("large-a", phase=[{"phase_name": "Copper", "orientation": {"grain_count": base}}])
        self.create_object("large-b", phase=[{"phase_name": "Copper", "orientation": {"grain_count": base + 1}}])
        response = self.statistics()
        box = response.context["primary_distributions"][1]["box"]
        self.assertEqual(box["values"], [Decimal(str(base)), Decimal(f"{base}.25"), Decimal(f"{base}.5"),
                                         Decimal(f"{base}.75"), Decimal(str(base + 1))])
        self.assertEqual((box["count"], box["object_count"]), (0, 0))
        self.assertNotContains(response, 'class="charts-box-selection"')
        singleton = self.statistics(range=f"grain_count:{base}:{base}:1")
        grains = singleton.context["primary_distributions"][1]
        self.assertTrue(grains["box_plot"]["constant"])
        self.assertEqual(grains["box"]["object_count"], 1)
        self.assertEqual([record["id"] for record in self.get_statistics(grains["box"]["url"]).context["objects_page"]], [first.pk])

    def test_texture_bubbles_preserve_overlapping_categories_and_full_names(self):
        """
        Independent texture bubbles keep category counts and complete linked labels
        """
        long_name = "An explicitly reported very long texture description " * 8
        self.create_object("two-textures", phase=[{"phase_name": "Copper", "orientation": {"texture_type": "Goss"}},
                                                  {"phase_name": "Nickel", "orientation": {"texture_type": "Random"}},
                                                  {"phase_name": "Steel", "orientation": {"texture_type": "goss"}}])
        self.create_object("long-texture", phase=[{"phase_name": "Copper", "orientation": {"texture_type": long_name}}])
        response = self.statistics()
        self.assertEqual(response.context["texture_category"]["available"], 2)
        self.assertEqual(len(response.context["texture_plot"]["rows"]), 3)
        self.assertContains(response, long_name.strip())
        for row in response.context["texture_category"]["rows"]:
            self.assertEqual(row["count"], 1)
            self.assertEqual(self.get_statistics(row["url"]).context["total_objects"], 1)

    def test_statistics_totals_count_distinct_categories_and_selected_objects(self):
        """
        Totals deduplicate names and count accessible objects while ranges retain phase observations
        """
        self.create_object("multi-phase", global_temperature=25, units={"Temperature": "C"},
                           phase=[{"phase_name": "Copper", "orientation": {"grain_count": 0, "texture_type": "Goss"}},
                                  {"phase_name": "Nickel", "orientation": {"grain_count": 200, "texture_type": "Random"}},
                                  {"phase_name": "copper", "orientation": {"texture_type": "goss"}}])
        self.create_object("nickel", global_temperature=100, units={"Temperature": "C"},
                           phase=[{"phase_name": "Nickel", "orientation": {"grain_count": 343, "texture_type": "Random"}}])
        self.create_object("private", access="c", global_temperature=1500,
                           phase=[{"phase_name": "Private phase", "orientation": {"grain_count": 500}}])
        response = self.statistics()
        phases = response.context["categories"]["phase"]
        textures = response.context["categories"]["texture"]
        self.assertEqual({row["label"] for row in phases["rows"]}, {"Copper", "Nickel"})
        self.assertEqual({row["label"] for row in textures["rows"]}, {"Goss", "Random"})
        self.assertEqual([response.context[key] for key in
                          ("total_objects", "phase_count", "texture_count", "matching_count")], [2, 2, 2, 2])
        temperature, grains = response.context["primary_distributions"]
        self.assertEqual((temperature["minimum"], temperature["maximum"]), ("298.15", "373.15"))
        self.assertEqual((grains["minimum"], grains["maximum"], grains["observation_count"]), ("0", "343", 3))
        self.assertNotContains(response, "Private phase")
        selected = self.statistics(phase="Copper")
        temperature, grains = selected.context["primary_distributions"]
        self.assertEqual((temperature["minimum"], temperature["maximum"]), ("298.15", "298.15"))
        self.assertEqual((grains["minimum"], grains["maximum"]), ("0", "200"))
        self.assertEqual(selected.context["total_objects"], 1)
        self.assertEqual([selected.context[key] for key in
                          ("phase_count", "texture_count", "matching_count")], [2, 2, 1])

    def test_separate_records_page_retains_exact_selection_and_invalid_scopes(self):
        """
        Moving the object list out of Charts preserves permissions and every active condition
        """
        wanted = self.create_object("selected", access="c")
        self.create_object("unselected", access="c", software="Other software")
        self.create_object("public-other", owner=self.other)
        shared = self.create_object("shared", owner=self.other, access="c")
        shared.shared_users.add(self.viewer)
        response = self.statistics(scope="mine", include_private="1", software="Abaqus CAE",
                                  range="temperature:298:298:1", result="matching_response")
        records = self.get_statistics(response.context["records_url"])
        self.assertTemplateUsed(records, "charts/records.html")
        self.assertEqual([row["id"] for row in records.context["objects_page"]], [wanted.pk])
        self.assertContains(records, 'class="charts-records"')
        self.assertNotContains(records, 'class="charts-dashboard-grid"')
        self.assertNotContains(records, "Source records")
        overview = self.get_statistics(records.context["overview_url"])
        self.assertTemplateUsed(overview, "charts/index.html")
        self.assertEqual(overview.context["total_objects"], 2)
        self.assertEqual(overview.context["active_filters"], [])
        self.assertNotContains(overview, 'aria-label="Selected statistics"')
        for query in ({"scope": ["mine", "public"]}, {"scope": ""},
                      {"scope": "mine", "include_private": ["1", "0"]},
                      {"scope": "mine", "include_private": ""}):
            with self.subTest(query=query):
                invalid = self.statistics(**query)
                records = self.get_statistics(invalid.context["records_url"])
                self.assertTrue(records.context["filter_errors"])
                self.assertEqual(records.context["total_objects"], 0)
                self.assertEqual(self.get_statistics(records.context["overview_url"]).context["total_objects"], 0)

    def test_fixed_statistics_respect_scope_and_chart_selection(self):
        """
        Every chart describes the same selected records without exposing private metadata
        """
        self.create_object("own-public")
        self.create_object("other-public", owner=self.other, software="Public solver",
                           phase=[{"phase_name": "Nickel"}])
        self.create_object("own-private", access="c", software="Private solver",
                           phase=[{"phase_name": "Iron"}])
        shared = self.create_object("shared-private", owner=self.other, access="c", software="Shared secret")
        shared.shared_users.add(self.viewer)
        self.create_object("hidden-private", owner=self.other, access="c", software="Hidden secret")
        cases = [({}, {"Abaqus", "Public solver"}),
                 ({"phase": "Copper"}, {"Abaqus"}),
                 ({"scope": "mine"}, {"Abaqus"}),
                 ({"scope": "mine", "include_private": "1"}, {"Abaqus", "Private solver"})]
        for query, expected in cases:
            with self.subTest(query=query):
                response = self.statistics(**query)
                self.assertEqual({row["label"] for row in response.context["software_category"]["rows"]}, expected)
                self.assertNotContains(response, 'id="charts-filter-form"')
                self.assertNotContains(response, "Shared secret")
                self.assertNotContains(response, "Hidden secret")
        self.assertEqual(self.statistics(phase="Copper").context["total_objects"], 1)

    def test_selection_chips_retain_repeated_conditions_and_preferences(self):
        """
        Removing one bookmarked condition preserves every other requirement
        """
        self.create_object(software=["Abaqus CAE", "DAMASK"],
                           phase=[{"phase_name": "Copper"}, {"phase_name": "Nickel"}])
        query = {"scope": "mine", "include_private": "1", "phase": ["Copper", "Nickel"],
                 "software": ["Abaqus CAE", "DAMASK"], "coverage": "matching", "result": ["stress", "paired"],
                 "range": ["temperature:298:298:1", "grain_count:340:350:1"], "note": "temperature_excluded",
                 "material_group": "texture", "group": "loading_mode", "measure": "grain_count",
                 "page": "3", "show": "objects"}
        response = self.statistics(**query)
        chips = response.context["active_filters"]
        self.assertEqual(len(chips), 10)
        for chip in chips:
            params = parse_qs(urlsplit(chip["url"]).query)
            for key in ("scope", "include_private", "material_group", "group", "measure"):
                self.assertEqual(params[key], [query[key]])
            self.assertNotIn("page", params)
        first = parse_qs(urlsplit(chips[0]["url"]).query)
        self.assertEqual(first["phase"], ["Nickel"])
        self.assertEqual(first["software"], query["software"])
        self.assertEqual(first["range"], query["range"])
        self.assertEqual(first["note"], [query["note"]])

    def test_invalid_bookmarked_conditions_are_escaped_and_removable(self):
        """
        Invalid selections stay visible and can be removed without broadening other conditions
        """
        self.create_object()
        label = 'Unknown"><script>alert(1)</script>'
        response = self.statistics(software=label, coverage="invalid", range="temperature:broken")
        self.assertEqual(response.context["total_objects"], 0)
        self.assertEqual(response.context["base_count"], 1)
        self.assertTrue(response.context["filter_errors"])
        chips = response.context["active_filters"]
        self.assertEqual(len(chips), 3)
        self.assertNotContains(response, "<script>alert(1)</script>")
        for chip in chips:
            selected = self.get_statistics(chip["url"])
            self.assertEqual(selected.context["total_objects"], 0)
        interval = self.get_statistics(chips[-1]["url"])
        self.assertNotIn("range", parse_qs(urlsplit(chips[-1]["url"]).query))
        self.assertTrue(interval.context["filter_errors"])
        cleared = self.get_statistics(response.context["clear_url"])
        self.assertEqual(cleared.context["total_objects"], 1)

    def test_fixed_charts_count_records_separately_from_phase_observations(self):
        """
        Repeated labels count each record once while numeric phases retain their observations
        """
        phase = {"phase_name": "Copper", "orientation": {"grain_count": 343, "texture_type": "Goss"}}
        self.create_object("multi", software=["Abaqus CAE", "abaqus cae", "DAMASK"], phase=[phase, phase])
        self.create_object("missing", phase=[{"phase_name": "Copper"}], global_temperature=None)
        self.create_object("invalid-temperature", phase=[{"phase_name": "Copper"}],
                           units={"Temperature": "unknown"})
        self.create_object("own-private", access="c", software="Private solver")
        shared = self.create_object("shared", owner=self.other, access="c", software="Shared solver")
        shared.shared_users.add(self.viewer)
        response = self.statistics()
        software = {row["label"]: row["count"] for row in response.context["software_category"]["rows"]}
        self.assertEqual(software, {"Abaqus": 3, "DAMASK": 1})
        temperature, grains = response.context["primary_distributions"]
        self.assertEqual((temperature["object_count"], grains["object_count"]), (1, 1))
        self.assertEqual(grains["observation_count"], 2)
        self.assertEqual([(bucket["count"], bucket["object_count"]) for bucket in grains["bins"]], [(2, 1)])
        self.assertNotContains(response, "Private solver")
        self.assertNotContains(response, "Shared solver")
        selected = self.statistics(software="DAMASK")
        self.assertEqual(selected.context["total_objects"], 1)
        self.assertEqual({row["count"] for row in selected.context["software_category"]["rows"]}, {1})

    def test_missing_values_keep_empty_distribution_cards_and_selected_conditions(self):
        """
        Missing optional metadata cannot hide a scientific distribution or invent a value
        """
        self.create_object(phase=[{"phase_name": "Copper"}], global_temperature=None, mechanical_BC=[])
        response = self.statistics()
        self.assertEqual(response.context["texture_count"], 0)
        for item in response.context["primary_distributions"]:
            self.assertEqual(item["object_count"], 0)
            self.assertEqual(item["plot"]["columns"], [])
        self.assertContains(response, 'data-statistic="temperature"')
        self.assertContains(response, 'data-statistic="grain_count"')
        selected = self.statistics(texture="Goss")
        self.assertEqual(selected.context["total_objects"], 0)
        self.assertEqual([chip["label"] for chip in selected.context["active_filters"]], ["Texture: Goss"])
        self.assertEqual(self.get_statistics(selected.context["active_filters"][0]["url"]).context["total_objects"], 1)

    def test_large_constant_grain_number_keeps_exact_bounds_and_a_readable_tick(self):
        """
        Compact axis labels cannot change the exact constant interval or its linked records
        """
        count = 10 ** 80 + 123
        self.create_object(phase=[{"phase_name": "Copper", "orientation": {"grain_count": count}}])
        response = self.statistics()
        item = response.context["primary_distributions"][1]
        self.assertEqual(Decimal(item["minimum"]), count)
        self.assertEqual(Decimal(item["maximum"]), count)
        self.assertLessEqual(len(item["plot"]["x_ticks"][0]["label"]), 14)
        bucket = item["bins"][0]
        self.assertEqual((Decimal(bucket["low"]), Decimal(bucket["high"])), (count, count))
        selected = self.get_statistics(bucket["url"])
        self.assertEqual(selected.context["total_objects"], 1)

    def test_pie_and_output_bars_preserve_exact_combined_filtering(self):
        """
        Disjoint coverage slices and overlapping output bars keep their original semantics
        """
        self.create_object("matching")
        self.create_object("different-components", stress={"stress_11": [0, 1]},
                           total_strain={"strain_22": [0, .01]}, plastic_strain={})
        response = self.statistics(coverage="all")
        self.assertEqual(response.context["total_objects"], 2)
        self.assertFalse(response.context["filter_errors"])
        self.assertEqual(response.context["active_filters"], [])
        self.assertEqual([row["count"] for row in response.context["coverage_rows"]], [1, 1])
        self.assertEqual({row["key"]: row["count"] for row in response.context["output_plot"]["rows"]},
                         {"stress": 2, "total_strain": 2, "plastic_strain": 1})
        for query, count in (({"coverage": "matching", "result": "plastic_strain"}, 1),
                             ({"coverage": "without_matching", "result": "plastic_strain"}, 0),
                             ({"coverage": "all", "result": "plastic_strain"}, 1)):
            self.assertEqual(self.statistics(**query).context["total_objects"], count)
        for value in (["all", "matching"], ["all", "invalid"], ""):
            selected = self.statistics(coverage=value)
            self.assertTrue(selected.context["filter_errors"])
            self.assertEqual(selected.context["total_objects"], 0)
            self.assertEqual(selected.context["base_count"], 2)

    def test_invalid_scope_choices_cannot_generate_statistics(self):
        """
        Invalid access selectors stay invalid after removing unrelated chart conditions
        """
        self.create_object("public")
        self.create_object("private", access="c", software="Private solver")
        cases = ({"scope": "unknown"}, {"scope": ""}, {"scope": ["mine", "public"]},
                 {"scope": "mine", "include_private": ""},
                 {"scope": "mine", "include_private": "invalid"},
                 {"scope": "mine", "include_private": ["1", "0"]})
        for query in cases:
            with self.subTest(query=query):
                response = self.statistics(phase="Copper", **query)
                self.assertTrue(response.context["filter_errors"])
                self.assertEqual(response.context["total_objects"], 0)
                self.assertEqual(response.context["base_count"], 0)
                self.assertNotContains(response, "Private solver")
                removed = self.get_statistics(response.context["active_filters"][0]["url"])
                self.assertTrue(removed.context["filter_errors"])
                self.assertEqual(removed.context["total_objects"], 0)
                self.assertEqual(removed.context["base_count"], 0)

    def test_clear_selection_keeps_private_scope_and_valid_preferences(self):
        """
        Clearing chart selections retains the current scope without retaining invalid conditions
        """
        self.create_object("own", access="c", global_temperature=None)
        query = {"scope": "mine", "include_private": "1", "range": ["discretization_count:2744:2744:1", "unknown:0:1:1"],
                 "note": ["temperature_excluded", "invalid"], "material_group": "texture",
                 "group": "loading_mode", "measure": "grain_count", "page": "2"}
        response = self.statistics(**query)
        self.assertEqual(response.context["total_objects"], 0)
        interval_chip = next(chip for chip in response.context["active_filters"] if chip["label"].startswith("Discretization count:"))
        preserved = parse_qs(urlsplit(interval_chip["url"]).query)
        self.assertEqual(preserved["range"], ["unknown:0:1:1"])
        self.assertEqual(preserved["note"], query["note"])
        cleared = self.get_statistics(response.context["clear_url"])
        self.assertEqual(cleared.context["total_objects"], 1)
        self.assertTrue(cleared.context["include_private"])
        for key in ("material_group", "group"):
            self.assertEqual(cleared.context[key], query[key])
        self.assertEqual(cleared.context["active_measure"], "grain_count")

    def test_public_and_own_scopes_exclude_received_private_records(self):
        """
        Private uploads require an explicit opt-in and shared data stays outside statistics
        """
        own = self.create_object("own", access="c", software="Own solver")
        own_public = self.create_object("own-public", software="Own public solver")
        public = self.create_object("public", owner=self.other, access="all", software="Public solver")
        shared = self.create_object("shared", owner=self.other, access="c", software="Shared solver")
        shared.shared_users.add(self.viewer, self.other)
        self.create_object("hidden", owner=self.other, access="c", software="Secret solver")
        cases = [({}, {own_public.pk, public.pk}),
                 ({"scope": "public", "include_private": "1"}, {own_public.pk, public.pk}),
                 ({"scope": "mine"}, {own_public.pk}),
                 ({"scope": "mine", "include_private": "0"}, {own_public.pk}),
                 ({"scope": "mine", "include_private": "1"}, {own.pk, own_public.pk})]
        for query, ids in cases:
            with self.subTest(query=query):
                response = self.statistics(**query)
                self.assertEqual(response.context["total_objects"], len(ids))
                self.assertEqual({row["id"] for row in response.context["objects_page"]}, ids)
                self.assertNotContains(response, "Secret solver")
                self.assertNotContains(response, "Shared solver")
                matching = self.get_statistics(response.context["matching_url"])
                self.assertEqual(matching.context["total_objects"], response.context["matching_count"])
                self.assertEqual({row["id"] for row in matching.context["objects_page"]}, ids)
                for row in response.context["categories"]["software"]["rows"]:
                    selected = self.get_statistics(row["url"])
                    self.assertEqual(selected.context["total_objects"], row["count"])
                    self.assertTrue({item["id"] for item in selected.context["objects_page"]} <= ids)
        self.assertEqual(self.statistics(software="Secret solver").context["total_objects"], 0)
        self.assertEqual(self.statistics(software="Own solver").context["total_objects"], 0)
        self.assertEqual(self.statistics(scope="mine", include_private="1", software="Shared solver").context["total_objects"], 0)
        self.client.logout()
        self.assertEqual(self.get_statistics(reverse("charts")).status_code, 302)

    def test_multiple_phases_and_descriptions_count_each_object_once(self):
        """
        Repeated labels never inflate category counts or distinct phase totals
        """
        obj = self.create_object(software=[" Abaqus CAE ", "abaqus cae", "DAMASK"])
        phase = obj.data["phase"][0]
        obj.data["phase"] = [phase, copy.deepcopy(phase), {"phase_name": "Nickel"}]
        obj.save()
        self.create_object("two", software="ABAQUS CAE")
        response = self.statistics()
        phases = {row["label"]: row["count"] for row in response.context["categories"]["phase"]["rows"]}
        software = {row["label"].casefold(): row["count"] for row in response.context["categories"]["software"]["rows"]}
        self.assertEqual(phases, {"Copper": 2, "Nickel": 1})
        self.assertEqual({row["label"]: row["percent"] for row in response.context["categories"]["phase"]["rows"]},
                         {"Copper": 100, "Nickel": 50})
        self.assertEqual(software, {"abaqus": 2, "damask": 1})
        self.assertEqual(response.context["phase_count"], 2)

    def test_phase_reference_suffix_groups_names_once_per_object(self):
        """
        Count a phase once even when an object repeats it with the test suffix
        """
        self.create_object("plain-phase")
        self.create_object("reference-phase", phase=[{"phase_name": "Copper (synthetic reference)"}])
        repeated = self.create_object("repeated-phase", phase=[
            {"phase_name": "Copper"},
            {"phase_name": " copper (SYNTHETIC REFERENCE) "},
            {"phase_name": "Steel (synthetic reference)"},
            {"phase_name": "Titanium (synthetic reference)"},
            {"phase_name": "Aluminium (synthetic reference)"},
        ])
        original = copy.deepcopy(repeated.data)

        response = self.statistics()
        rows = response.context["phase_category"]["rows"]
        self.assertEqual({row["label"]: row["count"] for row in rows},
                         {"Copper": 3, "Steel": 1, "Titanium": 1, "Aluminium": 1})
        self.assertEqual(response.context["phase_count"], 4)
        self.assertEqual(rows[0]["percent"], 100)
        self.assertEqual(["".join(row["label_lines"]) for row in response.context["phase_plot"]["rows"]],
                         ["Copper", "Aluminium", "Steel", "Titanium"])
        repeated.refresh_from_db()
        self.assertEqual(repeated.data, original)
        self.assertEqual(self.client.get(reverse("json_data_export", args=[repeated.pk])).json(), original)

    def test_phase_grouping_preserves_other_parenthetical_qualifiers(self):
        """
        Remove only the trailing test marker without inventing an empty name
        """
        self.create_object(phase=[
            {"phase_name": "Copper (FCC)"},
            {"phase_name": "Copper (FCC) (synthetic reference)"},
            {"phase_name": "Steel (austenite)"},
            {"phase_name": "Copper (synthetic reference) aged"},
            {"phase_name": "(synthetic reference)"},
        ])
        response = self.statistics()
        self.assertEqual({row["label"]: row["count"] for row in response.context["phase_category"]["rows"]},
                         {"Copper (FCC)": 1, "Steel (austenite)": 1,
                          "Copper (synthetic reference) aged": 1, "(synthetic reference)": 1})

    def test_phase_alias_bookmarks_keep_scope_and_original_object_descriptions(self):
        """
        Match grouped phase names without exposing private data or rewriting labels
        """
        plain = self.create_object("plain-phase")
        reference = self.create_object("reference-phase", phase=[{"phase_name": "Copper (synthetic reference)"}])
        private = self.create_object("private-phase", access="c", phase=[{"phase_name": "Copper (synthetic reference)"}])
        shared = self.create_object("received-phase", owner=self.other, access="c",
                                    phase=[{"phase_name": "Copper (synthetic reference)"}])
        shared.shared_users.add(self.viewer)
        self.create_object("different-phase", phase=[{"phase_name": "Copper (FCC)"}])
        for scope, include_private, expected in (
            ("public", "0", {plain.pk, reference.pk}),
            ("mine", "0", {plain.pk, reference.pk}),
            ("mine", "1", {plain.pk, reference.pk, private.pk}),
        ):
            for label in ("Copper", " copper (SYNTHETIC REFERENCE) ", ["Copper", "Copper (synthetic reference)"]):
                with self.subTest(scope=scope, include_private=include_private, label=label):
                    response = self.statistics(scope=scope, include_private=include_private, phase=label)
                    objects = {row["id"]: row for row in response.context["objects_page"]}
                    self.assertEqual(set(objects), expected)
                    self.assertEqual(objects[reference.pk]["phase_label"], "Copper (synthetic reference)")
        self.assertEqual(self.statistics(phase="Cop").context["total_objects"], 0)

    def test_abaqus_aliases_share_one_category_without_changing_source_data(self):
        """
        Known software names deduplicate per object and keep old bookmarks usable
        """
        aliases = ["Abaqus", "abaqus/cae", "Abaqus CAE", " ABAQUS "]
        objects = [self.create_object(str(index), software=name) for index, name in enumerate(aliases)]
        repeated = self.create_object("repeated", software=aliases + ["DAMASK"])
        self.create_object("different-product", software="Abaqus Explicit")
        self.create_object("own-private-alias", access="c", software="Abaqus CAE")
        shared = self.create_object("shared-alias", owner=self.other, access="c", software="abaqus/cae")
        shared.shared_users.add(self.viewer)
        response = self.statistics()
        self.assertEqual({row["label"]: row["count"] for row in response.context["software_category"]["rows"]},
                         {"Abaqus": 5, "Abaqus Explicit": 1, "DAMASK": 1})
        for name in aliases:
            with self.subTest(name=name):
                selected = self.statistics(software=name)
                self.assertEqual({row["id"] for row in selected.context["objects_page"]},
                                 {obj.pk for obj in objects} | {repeated.pk})
        self.assertEqual(self.statistics(software="aba").context["total_objects"], 0)
        for obj, name in zip(objects, aliases):
            obj.refresh_from_db()
            self.assertEqual(obj.data["software"], name)
        repeated.refresh_from_db()
        self.assertEqual(repeated.data["software"], aliases + ["DAMASK"])

    def test_category_filters_match_exact_names_on_the_same_object(self):
        """
        Combined conditions cannot match fragments or different records
        """
        wanted = self.create_object("wanted")
        self.create_object("other-software", software="DAMASK")
        self.create_object("other-phase", phase=[{"phase_name": "Copper oxide"}])
        response = self.statistics(phase=" copper ", software="ABAQUS CAE")
        self.assertEqual([row["id"] for row in response.context["objects_page"]], [wanted.pk])
        self.assertEqual(self.statistics(phase="Copper", software="aba").context["total_objects"], 0)
        for chip in response.context["active_filters"]:
            query = parse_qs(urlsplit(chip["url"]).query)
            self.assertEqual(len(set(query) & {"phase", "software"}), 1)

    def test_schema_spellings_wrappers_and_original_values_are_preserved(self):
        """
        Charts use the same recognized metadata as upload and detail
        """
        obj = self.create_object()
        raw = copy.deepcopy(obj.data)
        raw["Phase"] = raw.pop("phase")
        raw["Software used"] = raw.pop("software")
        raw["Global Temperature"] = [["298"]]
        del raw["global_temperature"]
        raw["Stress"] = {"Stress 33": ["0", "-100", "-150"]}
        del raw["stress"]
        raw["Total Strain"] = {"Strain 33": ["0", "-0.01", "-0.02"]}
        del raw["total_strain"]
        obj.data = raw
        obj.save()
        response = self.statistics()
        self.assertEqual(response.context["matching_count"], 1)
        self.assertEqual(response.context["distributions"][0]["median"], "298")
        self.assertEqual(response.context["categories"]["software"]["rows"][0]["count"], 1)
        obj.refresh_from_db()
        self.assertEqual(obj.data, raw)

    def test_phase_names_prefer_current_names_and_retain_legacy_fallbacks(self):
        """
        Identifiers are not guessed to be material names
        """
        self.create_object(phase=[{"phase_name": "Copper", "phase_identifier": "Old copper"},
                                  {"phase_identifier": "Legacy nickel"}, {"phase_id": 42}])
        response = self.statistics()
        self.assertEqual({row["label"] for row in response.context["categories"]["phase"]["rows"]},
                         {"Copper", "Legacy nickel"})

    def test_temperatures_convert_explicit_units_before_aggregation(self):
        """
        Physically identical temperatures share the same value and bin
        """
        self.create_object("kelvin")
        self.create_object("celsius", global_temperature=24.85, units={"Temperature": "Celsius"})
        self.create_object("fahrenheit", global_temperature=76.73, units={"Temperature": "Fahrenheit"})
        response = self.statistics()
        temperature = response.context["distributions"][0]
        self.assertEqual((temperature["minimum"], temperature["maximum"], temperature["median"]),
                         ("298", "298", "298"))
        self.assertEqual(temperature["observation_count"], 3)
        self.assertEqual(len(temperature["bins"]), 1)
        selected = self.get_statistics(temperature["bins"][0]["url"])
        self.assertEqual(selected.context["total_objects"], 3)

    def test_invalid_temperatures_and_count_values_are_excluded_not_zero(self):
        """
        Missing units, impossible temperatures and booleans cannot become observations
        """
        for index, (value, unit) in enumerate([(298, None), (298, "unknown"), (-1, "K"),
                                               (True, "K"), ("bad", "K"), (None, "K")]):
            self.create_object(str(index), global_temperature=value,
                               units={"Temperature": unit}, discretization_count=True,
                               phase=[{"phase_name": "Copper", "orientation": {"grain_count": False}}])
        response = self.statistics()
        for distribution in response.context["distributions"]:
            self.assertEqual(distribution["observation_count"], 0)
            self.assertEqual(distribution["bins"], [])
            self.assertEqual(distribution["excluded_objects"], 6)

    def test_grains_are_phase_observations_and_bins_link_to_distinct_objects(self):
        """
        Phase counts stay separate from the number of linked objects
        """
        obj = self.create_object(phase=[
            {"phase_name": "Copper", "orientation": {"grain_count": 10}},
            {"phase_name": "Nickel", "orientation": {"grain_count": 10}},
            {"phase_name": "Iron", "orientation": {"grain_number": "30"}},
        ])
        response = self.statistics()
        grains = response.context["distributions"][1]
        self.assertEqual(grains["observation_count"], 3)
        self.assertEqual(grains["object_count"], 1)
        self.assertEqual(grains["median"], "10")
        self.assertFalse(grains["constant"])
        self.assertEqual(grains["bins"][0]["count"], 2)
        self.assertEqual(grains["bins"][0]["object_count"], 1)
        selected = self.get_statistics(grains["bins"][0]["url"])
        self.assertEqual([row["id"] for row in selected.context["objects_page"]], [obj.pk])

    def test_histogram_boundaries_do_not_drop_or_double_count_values(self):
        """
        Every observation belongs to exactly one displayed numeric bin
        """
        for index in range(21):
            self.create_object(str(index), global_temperature=index * 10)
        response = self.statistics()
        bins = response.context["distributions"][0]["bins"]
        self.assertLessEqual(len(bins), 8)
        self.assertEqual(sum(item["count"] for item in bins), 21)
        seen = set()
        for item in bins:
            selected = self.get_statistics(item["url"])
            ids = {row["id"] for row in selected.context["objects_page"]}
            self.assertEqual(selected.context["total_objects"], item["count"])
            self.assertFalse(seen & ids)
            seen.update(ids)
        self.assertEqual(len(seen), 21)

    def test_invalid_filters_never_broaden_the_selection(self):
        """
        Malformed scope, result and numeric filters return errors and no records
        """
        self.create_object()
        cases = [{"scope": "everyone"}, {"result": "secret"}, {"note": "unknown"},
                 {"measure": "temperature", "lo": "NaN", "hi": "400"},
                 {"measure": "temperature", "lo": "400", "hi": "100"},
                 {"lo": "10"}, {"measure": "unknown", "lo": "1", "hi": "2"},
                 {"measure": "temperature", "lo": "1", "hi": "2", "inclusive": "maybe"},
                 {"range": ""}, {"range": "bad"}, {"range": "temperature:1:2:maybe"},
                 {"scope": ["mine", "all"]}, {"group": "unknown"}, {"component": "fake"},
                 {"include_private": "yes"}, {"include_private": ""}, {"include_private": ["0", "1"]},
                 {"coverage": "unknown"}, {"coverage": ""},
                 {"material_group": "software"}, {"material_group": ["phase", "texture"]},
                 {"group": ["software", "loading_mode"]},
                 {"curve": "-1"}, {"curve": "1e2"}, {"curve": "1" * 5000}]
        for query in cases:
            with self.subTest(query=query):
                response = self.statistics(**query)
                self.assertTrue(response.context["filter_errors"])
                self.assertEqual(response.context["total_objects"], 0)

    def test_removing_a_valid_range_preserves_other_invalid_conditions(self):
        """
        A removal link deletes its own interval even after a malformed parameter
        """
        self.create_object()
        response = self.statistics(range=["bad", "temperature:298:298:1", "grain_count:343:343:1"])
        for index, chip in enumerate(response.context["active_filters"][:2]):
            query = parse_qs(urlsplit(chip["url"]).query)
            self.assertEqual(query["range"][0], "bad")
            self.assertNotIn(("temperature:298:298:1", "grain_count:343:343:1")[index], query["range"])
            selected = self.get_statistics(chip["url"])
            self.assertTrue(selected.context["filter_errors"])
            self.assertEqual(selected.context["total_objects"], 0)
        corrected = self.get_statistics(response.context["active_filters"][-1]["url"])
        self.assertFalse(corrected.context["filter_errors"])
        self.assertEqual(corrected.context["total_objects"], 1)

    def test_successive_chart_selections_refine_the_same_objects(self):
        """
        Co-occurring labels and phase counts retain all earlier conditions
        """
        wanted = self.create_object("wanted", phase=[
            {"phase_name": "Copper", "orientation": {"grain_count": 10}},
            {"phase_name": "Nickel", "orientation": {"grain_count": 30}},
        ])
        self.create_object("other", global_temperature=500,
                           phase=[{"phase_name": "Nickel", "orientation": {"grain_count": 30}}])
        response = self.statistics(phase="Copper")
        nickel = next(row for row in response.context["categories"]["phase"]["rows"] if row["label"] == "Nickel")
        selected = self.get_statistics(nickel["url"])
        self.assertEqual(selected.context["total_objects"], nickel["count"])
        self.assertEqual(len(selected.context["active_filters"]), 2)
        for chip in selected.context["active_filters"]:
            self.assertEqual(len(parse_qs(urlsplit(chip["url"]).query)["phase"]), 1)
        response = self.statistics(measure="temperature", lo="298", hi="298")
        for value in ("10", "30"):
            grains = response.context["distributions"][1]
            bucket = next(item for item in grains["bins"]
                          if Decimal(item["low"]) <= Decimal(value) <= Decimal(item["high"]))
            response = self.get_statistics(bucket["url"])
            self.assertEqual(response.context["total_objects"], bucket["object_count"])
            self.assertEqual([row["id"] for row in response.context["objects_page"]], [wanted.pk])
        self.assertEqual(len(response.context["active_filters"]), 3)

    def test_result_and_note_selections_keep_previous_conditions(self):
        """
        Selecting another availability flag never adds records outside the selection
        """
        self.create_object("both", stress={"stress_33": [0]}, units={})
        self.create_object("strain-only", stress={}, units={})
        self.create_object("lengths-only", stress={"stress_33": [0]})
        response = self.statistics(result="stress", note="result_units")
        for key, rows in (("total_strain", response.context["result_rows"]),
                          ("unequal_lengths", response.context["note_rows"])):
            row = next(item for item in rows if item["key"] == key)
            selected = self.get_statistics(row["url"])
            self.assertEqual(selected.context["total_objects"], row["count"])
            self.assertEqual(selected.context["total_objects"], 1)

    def test_fahrenheit_bins_preserve_high_precision_extrema(self):
        """
        Repeating decimal conversions cannot fall outside rounded bin boundaries
        """
        for value in range(1, 10):
            self.create_object(str(value), global_temperature=value, units={"Temperature": "F"})
        response = self.statistics()
        distribution = response.context["distributions"][0]
        self.assertEqual(sum(item["count"] for item in distribution["bins"]), 9)
        for bucket in distribution["bins"]:
            selected = self.get_statistics(bucket["url"])
            self.assertEqual(selected.context["total_objects"], bucket["count"])

    def test_close_temperatures_keep_distinct_visible_bounds(self):
        """
        Formatting cannot collapse different intervals into identical labels
        """
        for index in range(9):
            self.create_object(str(index), global_temperature=298 + index / 100000000)
        response = self.statistics()
        distribution = response.context["distributions"][0]
        self.assertNotEqual(distribution["minimum"], distribution["maximum"])
        self.assertEqual(len({item["label"] for item in distribution["bins"]}), 8)
        columns = response.context["histogram"]["columns"]
        self.assertEqual(len({(item["low_label"], item["high_label"]) for item in columns}), 8)
        for item in columns:
            self.assertNotEqual(item["low_label"], item["high_label"])

    def test_grain_aliases_unwrap_scalars_and_reject_every_conflicting_spelling(self):
        """
        Grain number aliases follow scalar wrapper and conflict rules
        """
        for index, orientation in enumerate([
            {"grain_number": [["10"]]}, {"grain_number": 10, "Grain Number": 30},
            {"grain_count": 10, "Grain Number": "10"},
            {"grain_count": 10, "Grain Number": 30},
        ]):
            self.create_object(str(index), phase=[{"phase_name": "Copper", "orientation": orientation}])
        response = self.statistics()
        grains = response.context["distributions"][1]
        self.assertEqual(grains["observation_count"], 2)
        self.assertEqual(grains["minimum"], "10")
        self.assertEqual(grains["maximum"], "10")
        notes = {row["key"]: row["count"] for row in response.context["note_rows"]}
        self.assertEqual(notes["grain_conflicts"], 2)

    def test_non_11_and_equivalent_only_results_are_counted(self):
        """
        Mechanical availability recognizes components and supplied equivalent arrays
        """
        self.create_object("component-33")
        self.create_object("equivalents", stress={"equivalent_stress": [0, 100]},
                           total_strain={"equivalent_strain": [0, 0.1]}, plastic_strain={})
        response = self.statistics()
        counts = {row["key"]: row["count"] for row in response.context["result_rows"]}
        self.assertEqual(response.context["matching_count"], 2)
        self.assertEqual(counts["stress"], 2)
        self.assertEqual(counts["plastic_strain"], 1)
        self.assertEqual(counts["supplied_equivalent"], 1)
        self.assertEqual(counts["calculated_equivalent"], 0)

    def test_calculated_equivalents_respect_explicit_empty_fields(self):
        """
        Derivation is possible only for absent fields with all required components
        """
        stress = {f"stress_{key}": [0, 1] for key in ("11", "22", "33", "12", "13", "23")}
        self.create_object("derived", stress=stress)
        self.create_object("explicit-empty", stress={**stress, "equivalent_stress": []})
        response = self.statistics(result="calculated_equivalent")
        self.assertEqual(response.context["total_objects"], 1)
        self.assertEqual(response.context["objects_page"][0]["identifier"], "derived")

    def test_length_and_unit_notes_do_not_label_objects_invalid(self):
        """
        Different curve lengths remain inspectable with precise availability notes
        """
        obj = self.create_object(stress={"stress_33": [0, 1], "stress_23": [0]}, units={})
        response = self.statistics()
        counts = {row["key"]: row["count"] for row in response.context["note_rows"]}
        self.assertEqual(counts["unequal_lengths"], 1)
        self.assertEqual(counts["result_units"], 1)
        self.assertEqual(response.context["matching_count"], 1)
        notes = [row for row in response.context["note_rows"] if row["key"] == "unequal_lengths"]
        selected = self.get_statistics(notes[0]["url"])
        self.assertEqual(selected.context["objects_page"][0]["id"], obj.pk)
        self.assertNotContains(response, "Comparable")

    def test_boolean_or_malformed_arrays_do_not_count_as_results(self):
        """
        Only finite numeric mechanical arrays contribute to availability
        """
        self.create_object(stress={"stress_11": [False, True], "stress_22": ["NaN", 1]},
                           total_strain={"strain_11": [0, None]}, plastic_strain={})
        response = self.statistics()
        self.assertEqual(response.context["matching_count"], 0)
        counts = {row["key"]: row["count"] for row in response.context["result_rows"]}
        self.assertEqual(counts["stress"], 0)
        self.assertEqual(counts["total_strain"], 0)

    def test_curve_availability_checks_every_sample_without_numeric_overflow(self):
        """
        Preserve finite sample checks for large numbers and malformed array tails
        """
        for value, valid in (
            (0, True), (-1.5, True), (10 ** 308, True), (5e-324, True),
            (10 ** 309, False), (-10 ** 309, False),
            (float("inf"), False), (float("-inf"), False), (float("nan"), False),
            (False, False), (True, False), (None, False), ("1", False), ([1], False),
        ):
            with self.subTest(value=value):
                values = [0.0] * 4096 + [value]
                available, lengths, notes, components = curve_summary({
                    "stress": {"stress_11": values},
                    "total_strain": {"strain_11": [0, 1]},
                    "units": {"Stress": "MPa", "Strain": 1},
                })
                self.assertEqual("stress" in available, valid)
                self.assertEqual("matching_response" in available, valid)
                self.assertEqual("invalid_curves" in notes, not valid)
                self.assertEqual(lengths, {2, len(values)} if valid else {2})
                self.assertEqual(components, {"11"} if valid else set())

    def test_conflicting_functional_aliases_do_not_select_a_value(self):
        """
        Legacy conflicts remain accessible but do not drive statistics
        """
        self.create_object(**{"Global Temperature": 500})
        response = self.statistics()
        self.assertEqual(response.context["total_objects"], 1)
        self.assertEqual(response.context["distributions"][0]["observation_count"], 0)
        notes = {row["key"]: row["count"] for row in response.context["note_rows"]}
        self.assertEqual(notes["conflicting_metadata"], 1)

    def test_long_and_hostile_labels_are_escaped_and_all_categories_remain_available(self):
        """
        Uploaded labels cannot inject HTML and category limits never discard counts
        """
        hostile = '<img src=x onerror="alert(1)">'
        for index in range(12):
            self.create_object(str(index), software=hostile if index == 0 else f"Software {index}")
        response = self.statistics()
        self.assertEqual(len(response.context["categories"]["software"]["rows"]), 12)
        self.assertNotContains(response, hostile)
        self.assertContains(response, "&lt;img")
        self.assertEqual(response.context["total_objects"], 12)

    def test_pagination_keeps_filters_and_all_matching_objects(self):
        """
        Every selected record remains reachable without changing its statistical scope
        """
        for index in range(25):
            self.create_object(str(index))
        response = self.statistics(phase="Copper", scope="mine")
        page = response.context["objects_page"]
        self.assertEqual(page.paginator.count, 25)
        self.assertLess(len(page), 25)
        next_url = response.context["next_url"]
        query = parse_qs(urlsplit(next_url).query)
        self.assertEqual(query["phase"], ["Copper"])
        self.assertEqual(query["scope"], ["mine"])
        second = self.get_statistics(next_url)
        self.assertFalse({row["id"] for row in page} & {row["id"] for row in second.context["objects_page"]})
        self.assertEqual(second.context["total_objects"], 25)

    def test_empty_scope_keeps_controls_without_nan_or_phantom_categories(self):
        """
        Empty data remains a useful starting point with no fabricated percentages
        """
        response = self.statistics()
        self.assertEqual(response.context["total_objects"], 0)
        self.assertEqual(response.context["phase_count"], 0)
        self.assertContains(response, 'name="scope"')
        self.assertNotContains(response, "NaN")
        self.assertNotContains(response, "0 / 0")
        self.assertTrue(all(not group["rows"] for group in response.context["categories"].values()))

    def test_material_and_setup_preferences_are_independent(self):
        """
        Materials and simulation setup expose separate aggregate selections
        """
        self.create_object()
        response = self.statistics()
        self.assertEqual(response.context["material_group"], "phase")
        self.assertEqual(response.context["material_category"]["rows"][0]["label"], "Copper")
        self.assertEqual(response.context["group"], "software")
        self.assertEqual(response.context["selected_category"]["rows"][0]["label"], "Abaqus")
        self.assertEqual(dict(response.context["material_options"]), {"phase": "Phase", "texture": "Texture"})
        self.assertEqual(set(dict(response.context["group_options"])),
                         {"software", "elastic_model", "plastic_model", "loading_type", "loading_mode"})
        selected = self.statistics(material_group="texture", group="loading_mode")
        self.assertEqual(selected.context["material_category"]["rows"][0]["label"], "Goss")
        self.assertEqual(selected.context["material_plot"]["rows"][0]["count"], 1)
        self.assertEqual(selected.context["selected_category"]["rows"][0]["label"], "static")
        self.assertEqual(selected.context["category_plot"]["rows"][0]["count"], 1)
        for category in (selected.context["material_category"], selected.context["selected_category"]):
            row = category["rows"][0]
            drilled = self.get_statistics(row["url"])
            self.assertEqual(drilled.context["total_objects"], row["count"])
            self.assertEqual(drilled.context["material_group"], "texture")
            self.assertEqual(drilled.context["group"], "loading_mode")

    def test_legacy_category_preferences_map_to_materials(self):
        """
        Existing phase and texture bookmarks remain usable with the new panels
        """
        self.create_object()
        for group in ("phase", "texture"):
            with self.subTest(group=group):
                response = self.statistics(group=group)
                self.assertFalse(response.context["filter_errors"])
                self.assertEqual(response.context["material_group"], group)
                self.assertEqual(response.context["group"], "software")
        response = self.statistics(group="texture", material_group="phase")
        self.assertEqual(response.context["material_group"], "phase")
        self.assertEqual(response.context["group"], "software")

    def test_scope_control_resets_conditions_and_keeps_valid_legacy_preferences(self):
        """
        A deliberate scope change starts an unfiltered overview within that scope
        """
        self.create_object(software=["Abaqus CAE", "DAMASK"])
        query = {
            "scope": "mine", "include_private": "1", "phase": "Copper", "software": ["Abaqus CAE", "DAMASK"],
            "result": ["stress", "matching_response"], "range": ["temperature:298:298:1", "grain_count:343:343:1"],
            "coverage": "matching",
            "material_group": "texture", "group": "loading_mode", "measure": "grain_count",
            "curve": "999", "component": "33", "show": "objects", "page": "2",
        }
        response = self.statistics(**query)
        self.assertEqual(response.context["total_objects"], 1)
        self.assertEqual(len(response.context["active_filters"]), 8)
        self.assertEqual(dict(response.context["control_params"]["scope"]),
                         {"material_group": "texture", "group": "loading_mode", "measure": "grain_count"})
        changed = self.statistics(scope="public", **dict(response.context["control_params"]["scope"]))
        self.assertEqual(changed.context["active_filters"], [])
        self.assertEqual(changed.context["total_objects"], 1)
        invalid = self.statistics(group="unknown", measure="unknown")
        self.assertEqual(invalid.context["control_params"]["scope"], [])

    def test_matching_components_count_real_pairs_and_preserve_legacy_groups(self):
        """
        Availability distinguishes matching components from two unrelated groups
        """
        direct = self.create_object("matching-33")
        self.create_object("unmatched", stress={"stress_11": [0, 1]}, total_strain={"strain_33": [0, .1]})
        supplied = self.create_object("supplied", stress={"equivalent_stress": [8, 9]},
                                      total_strain={"equivalent_strain": [1, 2]})
        stress = {f"stress_{key}": [0, 1] for key in ("11", "22", "33", "12", "13", "23")}
        strain = {f"strain_{key}": [0, .01] for key in ("11", "22", "33", "12", "13", "23")}
        calculated = self.create_object("calculated", stress=stress, total_strain=strain)
        mixed = self.create_object("mixed", stress=stress, total_strain={"equivalent_strain": [0, .01]})
        self.create_object("explicit-empty", stress={**stress, "equivalent_stress": []},
                           total_strain={"equivalent_strain": [0, .01]})
        response = self.statistics()
        self.assertEqual(response.context["matching_count"], 4)
        self.assertEqual({row["key"] for row in response.context["output_rows"]},
                         {"stress", "total_strain", "plastic_strain"})
        self.assertEqual({row["key"] for row in response.context["extra_output_rows"]},
                         {"supplied_equivalent", "calculated_equivalent"})
        row = next(item for item in response.context["result_rows"] if item["key"] == "matching_response")
        self.assertEqual(row["count"], 4)
        selected = self.get_statistics(response.context["matching_url"])
        self.assertEqual({item["id"] for item in selected.context["objects_page"]},
                         {direct.pk, supplied.pk, calculated.pk, mixed.pk})
        self.assertEqual(self.statistics(result="paired").context["total_objects"], 6)
        legacy = self.statistics(result=["paired", "matching_response"])
        self.assertEqual(legacy.context["total_objects"], 4)
        for obj in (supplied, calculated, mixed):
            original = copy.deepcopy(obj.data)
            obj.refresh_from_db()
            self.assertEqual(obj.data, original)

    def test_legacy_curve_preferences_never_add_preview_or_escape_filters(self):
        """
        Old object selectors remain harmless after removing the duplicate curve
        """
        copper = self.create_object(stress={"stress_33": [0, 100, 40, -60]},
                                     total_strain={"strain_33": [0, .03, .01, -.02]})
        nickel = self.create_object("nickel", phase=[{"phase_name": "Nickel"}])
        hidden = self.create_object("hidden-curve", owner=self.other, access="c", stress={"stress_33": [0, 9876543]})
        for curve in (copper.pk, hidden.pk):
            response = self.statistics(phase="Nickel", curve=str(curve), component="33")
            self.assertEqual([row["id"] for row in response.context["objects_page"]], [nickel.pk])
            self.assertNotIn("curve", response.context)
            self.assertNotIn("curve_objects", response.context)
            self.assertNotContains(response, "charts-curve-svg")
            self.assertNotContains(response, "9876543")
            self.assertNotContains(response, "hidden-curve")
            row = response.context["material_category"]["rows"][0]
            self.assertNotIn("curve", parse_qs(urlsplit(row["url"]).query))

    def test_result_coverage_preserves_large_arrays_and_original_precision(self):
        """
        Check long curves without rewriting or converting every sample to Decimal
        """
        values = [10 ** 50 + index for index in range(12000)]
        obj = self.create_object(stress={"stress_33": values},
                                 total_strain={"strain_33": list(range(12002))})
        original = copy.deepcopy(obj.data)
        with cProfile.Profile() as profile:
            response = self.statistics(result="matching_response")
        conversions = sum(entry.callcount for entry in profile.getstats() if entry.code == number.__code__)
        self.assertLess(conversions, 100)
        self.assertEqual(response.context["matching_count"], 1)
        self.assertEqual(response.context["objects_page"][0]["points"], "3–12,002 points")
        self.assertNotIn("curve", response.context)
        self.assertNotContains(response, str(values[0]))
        notes = {row["key"]: row["count"] for row in response.context["note_rows"]}
        self.assertEqual(notes["unequal_lengths"], 1)
        obj.refresh_from_db()
        self.assertEqual(obj.data, original)

    def test_legacy_scopes_redirect_to_public_without_private_flag(self):
        """
        Old broad scopes cannot reintroduce owned or received private data
        """
        public = self.create_object("public")
        self.create_object("private", access="c")
        for scope in ("all", "shared"):
            response = self.get_statistics(reverse("charts"), {
                "scope": scope, "include_private": "1", "phase": "Copper", "result": "stress",
                "coverage": "matching", "group": "loading_mode", "material_group": "texture",
                "measure": "grain_count", "range": ["temperature:298:298:1", "grain_count:343:343:1"],
            })
            self.assertEqual(response.status_code, 302)
            query = parse_qs(urlsplit(response["Location"]).query)
            self.assertEqual(query["scope"], ["public"])
            self.assertNotIn("include_private", query)
            self.assertEqual(query["coverage"], ["matching"])
            self.assertEqual(query["range"], ["temperature:298:298:1", "grain_count:343:343:1"])
            self.assertEqual(query["phase"], ["Copper"])
            self.assertEqual(query["material_group"], ["texture"])
            self.assertEqual(query["group"], ["loading_mode"])
            selected = self.get_statistics(response["Location"])
            self.assertEqual([row["id"] for row in selected.context["objects_page"]], [public.pk])
        for query in ({"scope": "all", "include_private": "yes"},
                      {"scope": "shared", "result": "unknown"}, {"scope": ["all", "shared"]}):
            response = self.statistics(**query)
            self.assertTrue(response.context["filter_errors"])
            self.assertEqual(response.context["total_objects"], 0)

    def test_private_opt_in_survives_filter_links_clear_and_pagination(self):
        """
        Own private statistics stay explicitly scoped throughout chart navigation
        """
        for index in range(12):
            self.create_object(str(index), access="c")
        self.create_object("other-public", owner=self.other)
        query = {"scope": "mine", "include_private": "1", "phase": "Copper"}
        response = self.statistics(**query)
        self.assertEqual(response.context["total_objects"], 12)
        self.assertTrue(response.context["include_private"])
        self.assertEqual(response.context["base_count"], 12)
        self.assertEqual(parse_qs(urlsplit(response.context["clear_url"]).query),
                         {"scope": ["mine"], "include_private": ["1"]})
        urls = [response.context["next_url"], response.context["matching_url"],
                response.context["material_category"]["rows"][0]["url"],
                response.context["coverage_rows"][0]["url"]]
        for url in urls:
            params = parse_qs(urlsplit(url).query)
            self.assertEqual(params["scope"], ["mine"])
            self.assertEqual(params["include_private"], ["1"])
            selected = self.get_statistics(url)
            self.assertEqual(selected.context["total_objects"], 12)
            self.assertTrue(all(row["identifier"] != "other-public" for row in selected.context["objects_page"]))
        self.assertEqual(self.statistics(scope="mine").context["total_objects"], 0)

    def test_coverage_pie_is_exhaustive_and_links_preserve_the_selection(self):
        """
        Every selected object belongs to exactly one stress–strain coverage slice
        """
        matched = self.create_object("matched")
        equivalent = self.create_object("equivalent", stress={"equivalent_stress": [0, 1]},
                                         total_strain={"equivalent_strain": [0, .1]})
        unmatched = self.create_object("unmatched", stress={"stress_11": [0, 1]},
                                        total_strain={"strain_33": [0, .1]})
        absent = self.create_object("absent", stress={}, total_strain={}, plastic_strain={})
        conflict = self.create_object("conflict", **{"Global Temperature": 400})
        originals = {obj.pk: copy.deepcopy(obj.data) for obj in (matched, equivalent, unmatched, absent, conflict)}
        response = self.statistics(scope="mine", software="Abaqus CAE", material_group="texture")
        rows = {row["key"]: row for row in response.context["coverage_rows"]}
        self.assertEqual((rows["matching"]["count"], rows["without_matching"]["count"]), (2, 2))
        self.assertEqual(sum(row["count"] for row in rows.values()), response.context["total_objects"])
        self.assertEqual(sum(row["percent"] for row in rows.values()), 100)
        for key, ids in (("matching", {matched.pk, equivalent.pk}), ("without_matching", {unmatched.pk, absent.pk})):
            row = rows[key]
            selected = self.get_statistics(row["url"])
            self.assertEqual(selected.context["total_objects"], row["count"])
            self.assertEqual({item["id"] for item in selected.context["objects_page"]}, ids)
            params = parse_qs(urlsplit(row["url"]).query)
            self.assertEqual(params["software"], ["Abaqus CAE"])
            self.assertEqual(params["material_group"], ["texture"])
            self.assertEqual(params["scope"], ["mine"])
            self.assertEqual(len(selected.context["coverage_plot"]["slices"]), 1)
            self.assertTrue(selected.context["coverage_plot"]["slices"][0]["full_circle"])
        self.assertEqual(len(response.context["coverage_plot"]["slices"]), 2)
        self.assertTrue(all(not item["full_circle"] for item in response.context["coverage_plot"]["slices"]))
        self.assertEqual(self.statistics().context["total_objects"], 5)
        self.assertEqual(self.statistics().context["coverage_rows"][1]["count"], 3)
        empty = self.statistics(coverage=["matching", "without_matching"])
        self.assertFalse(empty.context["filter_errors"])
        self.assertEqual(empty.context["total_objects"], 0)
        self.assertEqual(empty.context["coverage_plot"]["slices"], [])
        self.assertEqual(empty.context["coverage_plot"]["total"], 0)
        for obj in (matched, equivalent, unmatched, absent, conflict):
            obj.refresh_from_db()
            self.assertEqual(obj.data, originals[obj.pk])
        without = self.statistics(coverage="without_matching")
        absent_row = next(row for row in without.context["objects_page"] if row["id"] == absent.pk)
        self.assertEqual(absent_row["result_label"], "No mechanical results")

    def test_histogram_uses_equal_width_intervals_and_retains_empty_bins(self):
        """
        Widely separated values occupy numeric intervals rather than category slots
        """
        for value in (1, 2, 100):
            self.create_object(str(value), global_temperature=value)
        response = self.statistics()
        distribution = response.context["distributions"][0]
        self.assertFalse(distribution["constant"])
        self.assertEqual([bucket["count"] for bucket in distribution["bins"]], [2, 0, 1])
        self.assertEqual({Decimal(bucket["high"]) - Decimal(bucket["low"]) for bucket in distribution["bins"]},
                         {Decimal(33)})
        self.assertEqual([bucket["inclusive"] for bucket in distribution["bins"]], [False, False, True])
        columns = response.context["histogram"]["columns"]
        self.assertAlmostEqual(columns[0]["width"], 322 / 3 - 1, places=2)
        self.assertEqual(columns[1]["plot_height"], 0)
        for bucket in distribution["bins"]:
            selected = self.get_statistics(bucket["url"])
            self.assertEqual(selected.context["total_objects"], bucket["object_count"])

    def test_constant_histogram_and_empty_pie_never_invent_observations(self):
        """
        Empty and identical values remain factual special cases for statistical charts
        """
        empty = self.statistics()
        self.assertEqual(empty.context["coverage_plot"]["total"], 0)
        self.assertEqual(empty.context["coverage_plot"]["slices"], [])
        self.create_object()
        self.create_object("same-temperature")
        response = self.statistics()
        distribution = response.context["distributions"][0]
        self.assertTrue(distribution["constant"])
        self.assertEqual(len(distribution["bins"]), 1)
        self.assertEqual(distribution["bins"][0]["low"], "298")
        self.assertEqual(distribution["bins"][0]["high"], "298")
        self.assertEqual(distribution["bins"][0]["count"], 2)
        self.assertEqual(response.context["histogram"]["columns"][0]["width"], 72)
        self.assertEqual(len(response.context["coverage_plot"]["slices"]), 1)
        self.assertTrue(response.context["coverage_plot"]["slices"][0]["full_circle"])

    def test_large_neighboring_counts_keep_exact_extrema_and_readable_offsets(self):
        """
        Large integer baselines never erase small differences in histogram tables
        """
        baseline = 10 ** 50
        objects = [self.create_object(str(index), discretization_count=baseline + index) for index in range(3)]
        response = self.statistics(measure="discretization_count")
        item = response.context["selected_distribution"]
        self.assertEqual(tuple(Decimal(item[key]) for key in ("minimum", "maximum", "median")),
                         (baseline, baseline + 2, baseline + 1))
        self.assertEqual(item["offset"], "+1e+50")
        self.assertEqual(len({bucket["label"] for bucket in item["bins"]}), 3)
        self.assertEqual(Decimal(item["bins"][0]["low"]), baseline)
        self.assertEqual(Decimal(item["bins"][-1]["high"]), baseline + 2)
        self.assertEqual(sum(bucket["count"] for bucket in item["bins"]), 3)
        columns = response.context["histogram"]["columns"]
        self.assertEqual(columns[0]["low_label"], "0")
        self.assertEqual(columns[-1]["high_label"], "2")
        self.assertEqual(len({(column["low_label"], column["high_label"]) for column in columns}), 3)
        self.assertTrue(all(len(column["low_label"]) < 20 for column in columns))
        for bucket in item["bins"]:
            selected = self.get_statistics(bucket["url"])
            self.assertEqual(selected.context["total_objects"], bucket["object_count"])
        for index, obj in enumerate(objects):
            obj.refresh_from_db()
            self.assertEqual(obj.data["discretization_count"], baseline + index)

    def test_even_median_preserves_half_steps_above_large_integer_baselines(self):
        """
        Decimal averaging retains fractional medians beyond the default precision
        """
        baseline = 10 ** 50
        self.create_object("first", discretization_count=baseline)
        self.create_object("second", discretization_count=baseline + 1)
        response = self.statistics(measure="discretization_count")
        item = response.context["selected_distribution"]
        self.assertEqual(item["median"], f"{baseline}.5")
        self.assertEqual(Decimal(item["minimum"]), baseline)
        self.assertEqual(Decimal(item["maximum"]), baseline + 1)
        self.assertEqual(item["offset"], "+1e+50")
        self.assertEqual(response.context["histogram"]["columns"][0]["high_label"], "0.5")
        self.assertEqual(sum(bucket["count"] for bucket in item["bins"]), 2)
