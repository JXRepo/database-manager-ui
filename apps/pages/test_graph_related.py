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

    def test_graph_scopes_narrow_access_and_label_objects_for_the_viewer(self):
        mine = JSONData.objects.create(owner=self.me, access_type="all", data={"title": "My public simulation"})
        self.public.shared_users.add(self.me)
        self.source.shared_users.add(self.other)
        home = self.client.get(reverse("graph"))
        for label in ("All accessible data", "Public only", "My data", "Shared with me"):
            self.assertContains(home, label)
        for scope, expected in {
            "all": {self.source.pk: "private", self.public.pk: "public", self.shared.pk: "shared", mine.pk: "public"},
            "public": {self.public.pk: "public", mine.pk: "public"},
            "mine": {self.source.pk: "private", mine.pk: "public"},
            "shared": {self.shared.pk: "shared"},
        }.items():
            with self.subTest(scope=scope):
                result = self.client.get(reverse("graph"), {"choose": 1, "scope": scope})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.context["option_page"].paginator.count, len(expected))
                choices = {row["pk"]: row["access"].key for row in result.context["object_options"]}
                self.assertEqual(choices, expected)
                self.assertNotContains(result, "Hidden simulation")
        for user, key in ((self.me, "private"), (self.other, "shared")):
            self.client.force_login(user)
            for url in (f"/graph/?object={self.source.pk}", reverse("json_data_detail", args=[self.source.pk]) + "?tab=graph"):
                page = self.client.get(url)
                self.assertEqual(page.context["relationship_graph"]["nodes"][0]["access"].key, key)
                self.assertContains(page, f'data-record-access="{key}"', count=1)

    def test_scope_and_current_graph_survive_browsing_without_exposing_excluded_objects(self):
        JSONData.objects.bulk_create([
            JSONData(owner=self.other, access_type="all", data={"title": f"Public simulation {i}"}) for i in range(26)
        ])
        first = self.client.get("/graph/", {
            "scope": "public", "choose": 1, "object": self.public.pk, "view": "detailed", "q": "simulation",
        })
        self.assertEqual(first.context["option_page"].paginator.count, 27)
        second = self.client.get(first.context["next_objects_url"])
        self.assertEqual(second.context["data_object"].pk, self.public.pk)
        self.assertEqual(second.context["scope"], "public")
        self.assertEqual(len(second.context["object_options"]), 2)
        for url in (second.context["previous_objects_url"], second.context["graph_standalone_url"],
                    second.context["object_options"][0]["graph_url"], second.context["graph_detail_url"]):
            self.assertEqual(parse_qs(urlsplit(url).query)["scope"], ["public"])
        picker = self.client.get("/graph/", {"choose": 1, "object": self.source.pk, "view": "detailed"})
        public_url = next(option["url"] for option in picker.context["scope_options"] if option["key"] == "public")
        self.assertNotIn("object", parse_qs(urlsplit(public_url).query))
        public = self.client.get(public_url)
        self.assertEqual(public.context["graph_view_mode"], "detailed")
        self.assertIsNone(public.context["data_object"])
        self.assertNotContains(public, "Shared experiment")
        self.assertEqual(self.client.get("/graph/", {"object": self.source.pk, "scope": "public"}).status_code, 404)

    def test_related_scope_filters_candidates_before_matching_and_keeps_source_explicit(self):
        mine = JSONData.objects.create(owner=self.me, data={"title": "My simulation", "software": "LAMMPS"})
        self.public.shared_users.add(self.me)
        for key, record in (("public", self.public), ("mine", mine), ("shared", self.shared)):
            with self.subTest(scope=key):
                result = self.related(scope=key)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.context["match_count"], 1)
                self.assertEqual(result.context["inspected"]["pk"], record.pk)
                self.assertEqual(result.context["source"]["access"].key, "private")
                self.assertNotContains(result, "Hidden simulation")
                picked = self.client.get(result.context["inspected"]["toggle_url"])
                self.assertEqual([row["pk"] for row in picked.context["chosen"]], [self.source.pk, record.pk])
                switch = next(opt["url"] for opt in picked.context["scope_options"] if opt["key"] == "all")
                self.assertEqual(len(self.client.get(switch).context["chosen"]), 1)
                target = self.client.get(result.context["inspected"]["graph_url"])
                self.assertEqual(target.context["scope"], key)
                self.assertContains(target, f"rule=software&amp;scope={key}")
        self.assertContains(self.related(scope="public"), "The source is private")
        for param in ("pick", "focus"):
            self.assertEqual(self.related(scope="public", **{param: self.shared.pk}).status_code, 400)
        JSONData.objects.filter(pk=self.shared.pk).update(data={"title": "Needs indexing"})
        self.assertEqual(self.related(scope="public").context["match_count"], 1)
        self.assertEqual(self.related(scope="shared").status_code, 503)
        self.shared.shared_users.clear()
        self.assertEqual(self.related(scope="shared").context["match_count"], 0)
        self.assertNotContains(self.client.get("/graph/?choose=1&scope=shared"), "Needs indexing")

    def test_invalid_or_repeated_graph_scopes_do_not_expand_the_search(self):
        for scope in ("", "workspace", "unknown", ["public", "all"]):
            with self.subTest(scope=scope):
                for page in (self.client.get("/graph/", {"choose": 1, "scope": scope}), self.related(scope=scope)):
                    self.assertNotContains(page, "Shared experiment", status_code=400)

    def test_scoped_navigation_and_exports_recheck_access_without_storing_labels(self):
        record = self.shared
        url = reverse("json_data_detail", args=[record.pk])
        obj_url = reverse("json_data_export", args=[record.pk])
        semantic_url = reverse("object_knowledge_graph", args=[record.pk])
        page = self.client.get(url, {"tab": "graph", "scope": "shared", "view": "detailed"})
        self.assertEqual(page.context["relationship_graph"]["discovery_scope"], "Shared with me")
        for key in ("graph_standalone_url", "graph_detail_url", "graph_detail_graph_url",
                    "graph_compact_url", "graph_detailed_url"):
            self.assertEqual(self.client.get(page.context[key]).context["graph_scope"], "shared")
        self.assertEqual(self.client.get(obj_url).json(), record.data)
        semantic = self.client.get(semantic_url).json()
        self.assertNotIn("access", semantic["@graph"][0])
        record.refresh_from_db()
        self.assertNotIn("access", record.collection_summary)
        self.assertEqual(self.client.get(url, {"tab": "graph", "scope": "public"}).status_code, 404)
        self.assertEqual(self.client.get(url, {"tab": "graph", "scope": ["shared", "public"]}).status_code, 400)
        recipient = Client()
        recipient.force_login(User.objects.create_user(username="third-researcher"))
        for target in (f"/graph/?object={record.pk}", url, obj_url, semantic_url):
            self.assertEqual(recipient.get(target).status_code, 404)
        record.shared_users.remove(self.me)
        for target in (page.context["graph_standalone_url"], url, obj_url, semantic_url):
            self.assertEqual(self.client.get(target).status_code, 404)
        record.access_type = "all"
        record.save(update_fields=["access_type"])
        self.assertEqual(recipient.get(semantic_url).json(), semantic)
        self.assertEqual(recipient.get(obj_url).json(), record.data)
        self.assertContains(recipient.get(f"/graph/?object={record.pk}&scope=public"), 'data-record-access="public"')

    def test_workspace_graph_badges_follow_current_permissions(self):
        self.study.members.add(self.shared)
        selected = self.client.post(reverse("graph_selection_create"), {
            "selected_objects": [self.source.pk, self.public.pk, self.shared.pk],
        })
        for url in (reverse("collection_detail", args=[self.study.pk]), selected.url):
            page = self.client.get(url, {"panel": "explore", "links": "members"})
            nodes = page.context["relationship_graph"]["nodes"]
            self.assertEqual({n["object_pk"]: n["access"].key for n in nodes if "object_pk" in n}, {
                self.source.pk: "private", self.public.pk: "public", self.shared.pk: "shared",
            })
            self.assertContains(page, "data-record-access=", count=3)
            self.assertNotContains(page, "Hidden simulation")
            token = page.context["graph_context"]
            related = self.related(graph_context=token, scope="shared")
            self.assertEqual(related.context["match_count"], 1)
            local = next(opt for opt in related.context["scope_options"] if opt["key"] == "workspace")
            self.assertEqual(self.client.get(local["url"]).context["match_count"], 2)
        self.shared.shared_users.clear()
        page = self.client.get(reverse("collection_detail", args=[self.study.pk]), {"panel": "explore", "links": "members"})
        self.assertNotContains(page, "Shared experiment")
        self.assertNotContains(page, 'data-record-access="shared"')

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

    def test_graph_chooser_keeps_one_page_of_matching_labels(self):
        """Preserve pagination and last page recovery without storing every option"""
        from .graph import _object_choices
        from .research_collections import accessible_objects

        rows = JSONData.objects.bulk_create([
            JSONData(owner=self.me, data={"title": f"Quartz {i}", "identifier": f"Straße {i}"})
            for i in range(63)
        ])
        JSONData.objects.create(owner=self.other, data={"title": "Quartz", "identifier": "Straße"})
        for requested, expected in (("bad", 1), ("1", 1), ("2", 2), ("3", 3), ("0", 3), ("999", 3)):
            with self.subTest(page=requested):
                page, options = _object_choices(accessible_objects(self.me), "STRASSE quartz", requested, self.me)
                self.assertEqual(page.paginator.count, 63)
                self.assertEqual(page.number, expected)
                self.assertEqual([o["pk"] for o in options],
                                 [row.pk for row in rows[::-1][25 * (expected - 1):25 * expected]])
                self.assertEqual(list(page), options)
                self.assertIsInstance(page.paginator.object_list, range)

    def test_graph_chooser_searches_warm_titles_without_reading_simulation_arrays(self):
        from .graph import _object_choices
        from .research_collections import accessible_objects

        with CaptureQueriesContext(connection) as queries:
            page, choices = _object_choices(accessible_objects(self.me), "simulation", "1", self.me)
        self.assertEqual(page.paginator.count, 1)
        self.assertEqual([obj["pk"] for obj in choices], [self.public.pk])
        for query in queries:
            self.assertNotIn('"pages_jsondata"."data"', query["sql"])
        JSONData.objects.filter(pk=self.public.pk).update(data={"title": "New title"})
        page, choices = _object_choices(accessible_objects(self.me), "new title", "1", self.me)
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
