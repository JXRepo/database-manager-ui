"""Exercise scoped graph discovery, explicit evidence and study hand-off"""

from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .models import JSONData, ResearchCollection, TemporaryGraphSelection


class GraphRelatedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user(username="discover")
        cls.other = User.objects.create_user(username="other-discoverer")
        cls.source = JSONData.objects.create(owner=cls.me, data={
            "title": "Source", "software": "LAMMPS", "software_version": "3.01", "creator": "A",
            "creator_ORCID": ["0000-0002-1825-0097"], "relation": ["doi:10.1234/AB", "Mixed Case"],
            "phase": [{"phase_name": "Au", "constitutive_model": {"elastic_model_name": "Cubic"}}],
            "mechanical_BC": [{"loading_type": "force", "loading_mode": "cyclic"}],
            "microstructure": [{"microstructure_state_id": "S_abcd1234", "grid": {"status": "undeformed"}}],
        })
        cls.public = JSONData.objects.create(owner=cls.other, access_type="all", data={
            "title": "Public simulation", "software": " lammps ", "software_version": "3.01",
            "creator": ["Other name"], "creator_ORCID": ["https://orcid.org/0000-0002-1825-0097"],
            "phase": [{"phase_name": "Au"}, {"phase_name": "au", "constitutive_model": {"elastic_model_name": "Cubic"}}],
            "mechanical_BC": [{"loading_type": "force", "loading_mode": "static"}],
            "relation": ["https://doi.org/10.1234/ab", "mixed case"],
            "microstructure": [{"microstructure_state_id": "S_abcd1234", "grid": {"status": "undeformed"}}],
            "stress": {"stress_11": [87654321] * 5000},
        })
        cls.shared = JSONData.objects.create(owner=cls.other, data={
            "title": "Shared experiment", "software": "LAMMPS", "software_version": "3.1",
            "phase": [{"phase_name": "Cu", "constitutive_model": {"plastic_model_name": "Cubic"}}],
            "mechanical_BC": [{"loading_type": "force", "loading_mode": "cyclic"}],
            "relation": ["Mixed Case"], "creator": ["A"],
            "microstructure": [{"microstructure_state_id": "S_abcd1234", "grid": {"status": "deformed"}}],
        })
        cls.shared.shared_users.add(cls.me)
        cls.hidden = JSONData.objects.create(owner=cls.other, data={**cls.source.data, "title": "Hidden simulation"})
        cls.study = ResearchCollection.objects.create(owner=cls.me, title="Private study")
        cls.study.members.add(cls.source, cls.public, cls.hidden)
        cls.url = f"/graph/objects/{cls.source.pk}/related/"

    def setUp(self):
        self.client.force_login(self.me)

    def related(self, node="software", rule="software", **extra):
        return self.client.get(self.url, {"node": "relationship-" + node, "rule": rule, **extra})

    def test_links_on_both_object_views_and_scoped_accessible_evidence(self):
        for url in (f"/graph/?object={self.source.pk}", reverse("json_data_detail", args=[self.source.pk]) + "?tab=graph"):
            response = self.client.get(url)
            self.assertContains(response, "Find related data")
            self.assertContains(response, self.url + "?node=relationship-software&amp;rule=version")
        with CaptureQueriesContext(connection) as queries:
            response = self.related(focus=self.public.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["match_count"], 2)
        self.assertContains(response, "Why are these connected?")
        self.assertContains(response, "force · static")
        self.assertContains(response, "force · cyclic")
        self.assertContains(response, "Shared experiment")
        self.assertNotContains(response, "Hidden simulation")
        self.assertNotContains(response, "87654321")
        for query in queries:
            # The global navigation separately reads up to five sharing notifications.
            if 'FROM "pages_datanotification"' not in query["sql"]:
                self.assertNotIn('"pages_jsondata"."data"', query["sql"])
        self.shared.shared_users.clear()
        self.assertEqual(self.related().context["match_count"], 1)
        self.assertEqual(self.related(pick=self.shared.pk).status_code, 400)
        self.client.force_login(self.other)
        self.assertEqual(self.related().status_code, 404)
        self.client.logout()
        self.assertEqual(self.related().status_code, 302)

    def test_matching_rules_and_duplicate_entries(self):
        for node, rule, expected in (
            ("software", "version", self.public), ("phase-0", "phase", self.public),
            ("phase-0-model-0-elastic", "model", self.public), ("loading-0", "loading", self.shared),
            ("creator", "creator", self.shared), ("creator", "orcid", self.public),
            ("reference-0", "reference", self.public), ("reference-1", "reference", self.shared),
            ("snapshot-0", "state", self.public),
        ):
            with self.subTest(rule=rule):
                page = self.related(node, rule)
                self.assertEqual(page.status_code, 200)
                self.assertEqual(page.context["match_count"], 1)
                self.assertEqual(page.context["inspected"]["pk"], expected.pk)
        model = self.related("phase-0-model-0-elastic", "model")
        self.assertContains(model, "phase[0].constitutive_model.elastic_model_name")
        self.assertContains(model, "phase[1].constitutive_model.elastic_model_name")
        self.assertContains(model, "#relationship-phase-1-model-0-elastic-info")

    def test_graph_chooser_searches_warm_titles_without_reading_simulation_arrays(self):
        from .graph import _object_choices
        from .research_collections import accessible_objects

        with CaptureQueriesContext(connection) as queries:
            page, choices = _object_choices(accessible_objects(self.me), "simulation", "1")
        self.assertEqual(page.paginator.count, 1)
        self.assertEqual([obj["pk"] for obj in choices], [self.public.pk])
        for query in queries:
            self.assertNotIn('"pages_jsondata"."data"', query["sql"])
        JSONData.objects.filter(pk=self.public.pk).update(data={"title": "New title"})
        page, choices = _object_choices(accessible_objects(self.me), "new title", "1")
        self.assertEqual(choices[0]["title"], "New title")

    def test_invalid_queries_and_incomplete_index_fail_closed(self):
        for query in ({"node": "relationship-record"}, {"rule": "creator"}, {"rule": ["software", "version"]},
                      {"value": "different"}, {"scope": "workspace"}, {"graph_context": "invalid"},
                      {"page": "-2"}, {"pick": ["1"] * 4}, {"focus": self.hidden.pk}):
            with self.subTest(query=query):
                page = self.client.get(self.url, {"node": "relationship-software", "rule": "software", **query})
                self.assertEqual(page.status_code, 400)
                self.assertNotContains(page, "Hidden simulation", status_code=400)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        JSONData.objects.filter(pk=self.hidden.pk).update(data={"software": "LAMMPS"})
        self.assertEqual(self.related().context["match_count"], 2)
        JSONData.objects.filter(pk=self.public.pk).update(data={"software": "changed"})
        self.assertContains(self.related(), "index", status_code=503)

    def test_same_title_keeps_identifiers_visible_in_cards_evidence_and_selection(self):
        for obj, identifier in ((self.source, "example-a"), (self.public, "example-b")):
            obj.data.update(title="Same simulation name", identifier=identifier)
            obj.save(update_fields=["data"])
        response = self.related(pick=self.public.pk, focus=self.public.pk)
        markup = response.content.decode()
        canvas, rest = markup.split('<aside class="related-evidence"', 1)
        inspector, rest = rest.split('<form class="related-selection"', 1)
        picked = rest.split("</form>", 1)[0]
        for identifier in ("example-a", "example-b"):
            for block in (canvas, inspector, picked):
                self.assertTrue(identifier in block, f"Missing identifier {identifier}")

    def test_collection_and_temporary_scopes_and_explicit_scope_switch(self):
        selection = self.client.post(reverse("graph_selection_create"), {
            "selected_objects": [self.source.pk, self.public.pk],
        })
        for url in (reverse("collection_detail", args=[self.study.pk]), selection.url):
            workspace = self.client.get(url + "?panel=explore&links=members")
            token = workspace.context["graph_context"]
            response = self.related(graph_context=token)
            self.assertEqual(response.context["match_count"], 1)
            self.assertEqual(response.context["scope"], "workspace")
            self.assertNotContains(response, "Shared experiment")
            self.assertContains(response, "graph_context=")
            self.assertEqual(self.related(scope="all", graph_context=token).context["match_count"], 2)
            another = Client()
            another.force_login(self.other)
            page = another.get(f"/graph/objects/{self.public.pk}/related/", {
                "node": "relationship-software", "rule": "software", "graph_context": token,
            })
            self.assertEqual(page.status_code, 400)
            self.assertNotContains(page, "Private study", status_code=400)

    def test_bounded_pages_and_cross_page_selected_members(self):
        objects = JSONData.objects.bulk_create([
            JSONData(owner=self.me, data={"title": f"Case {i}", "software": "LAMMPS"}) for i in range(34)
        ])
        response = self.related(pick=[self.public.pk, objects[0].pk], focus=objects[-1].pk)
        self.assertEqual(response.context["match_count"], 36)
        self.assertEqual(len(response.context["rows"]), 25)
        self.assertEqual(len(response.context["drawn"]), 5)
        ids = [row["pk"] for row in response.context["drawn"]]
        self.assertEqual(len(set(ids)), 5)
        self.assertTrue({self.public.pk, objects[0].pk, objects[-1].pk}.issubset(ids))
        self.assertContains(response, "31 more")
        page = self.client.get(response.context["next_url"])
        self.assertEqual(len(page.context["rows"]), 11)
        self.assertEqual([row["pk"] for row in page.context["chosen"]], [self.source.pk, self.public.pk, objects[0].pk])

    def test_selection_actions_recheck_access_and_leave_saved_membership_unchanged(self):
        url = reverse("graph_selection_create")
        chosen = [self.source.pk, self.shared.pk]
        for action in ("compare", "curves", "save"):
            response = self.client.post(url, {"start": action, "selected_objects": chosen})
            self.assertEqual(response.status_code, 302)
            params = parse_qs(urlsplit(response.url).query)
            page = self.client.get(response.url)
            self.assertEqual(page.status_code, 200)
            if action == "save":
                self.assertContains(page, 'id="collection-save-panel" open')
            else:
                self.assertEqual(params["compare"], [",".join(map(str, chosen))])
                self.assertEqual(params["panel"], ["compare"])
                self.assertEqual(params["curve_open"], ["1" if action == "curves" else "0"])
        self.assertFalse(self.study.members.filter(pk=self.shared.pk).exists())
        self.shared.shared_users.clear()
        self.assertEqual(self.client.post(url, {"start": "compare", "selected_objects": chosen}).status_code, 400)
        self.assertEqual(self.client.post(url, {"start": "curves", "selected_objects": chosen[:1]}).status_code, 400)
        self.assertEqual(self.client.post(url, {"start": "unknown", "selected_objects": chosen[:1]}).status_code, 400)
        self.assertEqual(len(TemporaryGraphSelection.objects.get().selections), 3)
