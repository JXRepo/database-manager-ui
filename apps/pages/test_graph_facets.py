"""Verify matching evidence, indexing and repair without interpreting scientific labels"""

import json
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from .detail_relationships import build_relationship_graph
from .models import JSONData
from apps.dyn_api.metadata_compat import metadata_view


class GraphFacetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="facet-owner")

    def record(self, **fields):
        return JSONData.objects.create(owner=self.owner, data=fields)

    def test_existing_workers_can_finish_writes_during_deployment(self):
        """Previous workers can still upload and link objects while the build prepares the index"""
        from .models import CollectionRelationship

        old = MigrationExecutor(connection).loader.project_state([
            ("pages", "0020_collection_relationship_predicate"),
        ]).apps
        old_objects = old.get_model("pages", "JSONData").objects
        source = old_objects.create(owner_id=self.owner.pk, data={"software": "LAMMPS"})
        target = old_objects.create(owner_id=self.owner.pk, data={"software": "Abaqus"})
        group = old.get_model("pages", "ResearchCollection").objects.create(owner_id=self.owner.pk, title="Study")
        group.members.add(source, target)
        link = old.get_model("pages", "CollectionRelationship").objects.create(
            collection=group, source=source, target=target, label="Compared with",
        )
        self.assertEqual(CollectionRelationship.objects.get(pk=link.pk).evidence, "")
        self.assertEqual(JSONData.objects.get(pk=source.pk).graph_index_version, 0)
        call_command("backfill_graph_facets", all=True, stdout=StringIO())
        self.assertEqual(JSONData.objects.get(pk=source.pk).graph_facets.get().evidence[0]["value"], "LAMMPS")

    def test_evidence_has_local_nodes_and_never_contains_arrays_or_inferred_links(self):
        obj = self.record(
            software="LAMMPS", software_version="2.01", creator=["Author"],
            creator_ORCID=["https://orcid.org/0000-0002-1825-0097"],
            phase=[{"phase_id": "Au", "phase_name": "Gold", "constitutive_model": [
                {"elastic_model_name": "Cubic", "plastic_model_name": "Cubic",
                 "elastic_parameters": {"C11": 87654321}},
            ]}, {"phase_id": "Au"}],
            mechanical_BC=[{"loading_type": "Stress", "loading_mode": "Cyclic",
                            "applied_load": [{"magnitude": 87654321}]}],
            origin={"software": "Generator"}, relation=["doi:10.1234/AB", "Case sensitive text"],
            microstructure=[{"microstructure_state_id": "S_abcd1234", "grid": {"status": "undeformed"},
                             "voxels": [{"number": 87654321}]}],
            stress={"stress_11": [87654321] * 5000},
        )
        facets = list(obj.graph_facets.order_by("pk"))
        nodes = build_relationship_graph(metadata_view(obj.data), [])["nodes"]
        self.assertTrue({row.node for row in facets} <= {node["id"] for node in nodes})
        self.assertCountEqual([row.kind for row in facets], [
            "software", "version", "creator", "orcid", "phase", "model", "model", "loading",
            "reference", "reference", "state",
        ])
        self.assertEqual(len({row.digest for row in facets if row.kind == "model"}), 2)
        self.assertEqual(next(row.evidence for row in facets if row.kind == "loading"), [
            {"path": "mechanical_BC[0].loading_type", "value": "Stress"},
            {"path": "mechanical_BC[0].loading_mode", "value": "Cyclic"},
        ])
        self.assertEqual([row.evidence[0]["path"] for row in facets if row.kind == "phase"], ["phase[0].phase_name"])
        self.assertNotIn("87654321", json.dumps([row.evidence for row in facets]))

    def test_invalid_ambiguous_malformed_or_truncated_fields_do_not_link(self):
        obj = self.record(
            creator=["A", "B"], creator_ORCID=["0000-0002-1825-0097"],
            software=["A", "B"], software_version="1",
            phase=[{"phase_name": ["A", "B"]}, {"phase_id": "only an id"},
                   {"phase_name": "x" * 10000}, {"constitutive_model": {"plastic_model_name":
                    "No plasticity in this elastic reference"}}],
            relation=[None, " ", {"DOI": "10.1234/not-a-reference"}],
            microstructure=[{"microstructure_state_id": "S_1234abcd", "grid": {"status": "deformed"}},
                             {"microstructure_state_id": "S_ABCDEF12", "grid": {"status": "undeformed"}},
                             {"microstructure_state_id": "S_1234abcd"}],
            mechanical_BC=[{"loading_type": "stress"}, {"loading_mode": "cyclic"},
                           {"loading_type": "strain", "loadingType": "force", "loading_mode": "static"}],
        )
        self.assertCountEqual(obj.graph_facets.values_list("kind", flat=True),
                              ["creator", "creator", "software", "software"])
        obj = self.record(creator="A", creator_ORCID=["0000-0002-1825-0098"],
                          software="A", software_version=["1", "2"], relation="A", Relation="B")
        self.assertCountEqual(obj.graph_facets.values_list("kind", flat=True), ["creator", "software"])

    def test_atomic_save_bulk_insert_replacement_invalidation_and_restartable_backfill(self):
        from .graph_facets import INDEX_VERSION
        from .models import GraphFacet

        a, b = JSONData.objects.bulk_create([JSONData(owner=self.owner, data={"software": "v1"}),
                                            JSONData(owner=self.owner, data={"phase": [{"phase_name": "Au"}]})])
        self.assertEqual(GraphFacet.objects.count(), 2)
        a.data = {"software": "v2"}
        a.save(update_fields=["data"])
        self.assertEqual(a.graph_facets.get().evidence[0]["value"], "v2")
        JSONData.objects.bulk_create([JSONData(pk=a.pk, owner=self.owner, data={"creator": ["new"]})],
                                     update_conflicts=True, update_fields=["data"], unique_fields=["pk"])
        self.assertEqual(a.graph_facets.get().kind, "creator")
        deferred = JSONData.objects.defer("data").get(pk=b.pk)
        JSONData.objects.filter(pk=b.pk).update(data={"software": "current", "title": "Current title"})
        deferred.access_type = "all"
        deferred.save()
        b.refresh_from_db()
        self.assertNotEqual(b.graph_index_version, INDEX_VERSION)
        a.data = {"software": "changed"}
        JSONData.objects.bulk_update([a], ["data"])
        self.assertFalse(JSONData.objects.filter(graph_index_version=INDEX_VERSION).exists())
        log = StringIO()
        call_command("backfill_graph_facets", limit=1, stdout=log)
        self.assertEqual(JSONData.objects.filter(graph_index_version=INDEX_VERSION).count(), 1)
        call_command("backfill_graph_facets", all=True, stdout=log)
        self.assertEqual(a.graph_facets.get().evidence[0]["value"], "changed")
        self.assertEqual(b.graph_facets.get().evidence[0]["value"], "current")
        b.refresh_from_db()
        self.assertEqual(b.collection_summary["title"], "Current title")
        with CaptureQueriesContext(connection) as queries:
            call_command("backfill_graph_facets", all=True, stdout=log)
        self.assertFalse(any('"pages_jsondata"."data"' in query["sql"] for query in queries))
        self.assertEqual(GraphFacet.objects.count(), 2)
        a.delete()
        b.delete()
        self.assertFalse(GraphFacet.objects.exists())

    def test_graph_index_write_failure_rolls_back_record_and_summary(self):
        obj = self.record(title="Original", software="Original solver")
        with patch("apps.pages.models.GraphFacet.store", side_effect=RuntimeError("index unavailable")):
            with self.assertRaises(RuntimeError):
                obj.data = {"title": "New title", "software": "New solver"}
                obj.save(update_fields=["data"])
            with self.assertRaises(RuntimeError):
                JSONData.objects.bulk_create([JSONData(owner=self.owner, data={"software": "Another solver"})])
        obj.refresh_from_db()
        self.assertEqual(JSONData.objects.count(), 1)
        self.assertEqual(obj.data["title"], "Original")
        self.assertEqual(obj.collection_summary["title"], "Original")
        self.assertEqual(obj.graph_facets.get().evidence[0]["value"], "Original solver")

    def test_large_numeric_software_version_cannot_break_an_otherwise_valid_save(self):
        obj = self.record(software="Solver", software_version=10**400)
        self.assertEqual(obj.graph_facets.get(kind="software").evidence[0]["value"], "Solver")
        self.assertEqual(obj.data["software_version"], 10**400)
