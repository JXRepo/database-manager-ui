import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.dyn_api.metadata_compat import metadata_view
from .detail_relationships import build_relationship_graph
from .models import JSONData


class MicrostructureGraphTests(TestCase):
    """Trace recorded geometry provenance and ordered state summaries to one object"""

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="snapshot-owner")

    def test_graph_and_export_preserve_source_positions_and_recorded_values(self):
        state_id = "S_01ab23cd"
        grain = {"grain_id": 8, "orientation": [0.123456789, 0, 0]}
        voxel = {"voxel_id": 4, "voxel_index": [1, 2, 3], "spatial_note": "Voxel-only sentinel"}
        raw = {
            "Software": "Solver", "origin": {"Software": "Grid maker", "System": "Geometry OS"},
            "Units": {"Time": "ms", "Length": "µm"},
            "Microstructure": [
                {"Time Point": ["1.0000000000000000001"], "Microstructure State ID": state_id,
                 "Grid": [{"Status": "deformed", "Grid Size": [["2.000000000000000003"], 3, 4],
                           "Grid Spacing": [1, 1, 1]}], "Voxels": [voxel] * 1200, "Grains": [grain]},
                None,
                {"time_point": 0, "microstructure_state_id": state_id,
                 "grid": {"status": "undeformed"}, "voxels": []},
            ],
        }
        record = JSONData.objects.create(owner=self.owner, data=raw)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("json_data_detail", args=[record.pk]), {"tab": "graph"})
        self.assertEqual(response.status_code, 200)
        graph = response.context["relationship_graph"]
        nodes = graph["nodes"]
        self.assertEqual([node["kind"] for node in nodes], ["record", "software", "geometry_origin", "snapshot", "snapshot"])
        origin = nodes[2]
        self.assertEqual((origin["label"], origin["field_path"], origin["predicate"]), ("Grid maker", "origin", "hasGeometryOrigin"))
        first, last = nodes[-2:]
        self.assertEqual((first["field_path"], last["field_path"]), ("microstructure[0]", "microstructure[2]"))
        self.assertEqual([node["parent"] for node in (first, last, origin)], [nodes[0]["id"]] * 3)
        self.assertNotContains(response, "Voxel-only sentinel")
        self.assertNotContains(response, "0.123456789")
        self.assertEqual(first["details"], [
            {"label": "State ID", "value": state_id}, {"label": "Time point", "value": "1.0000000000000000001"},
            {"label": "Time unit", "value": "ms"}, {"label": "Grid status", "value": "deformed"},
            {"label": "Grid size", "value": '["2.000000000000000003", 3, 4]'},
            {"label": "Grid spacing", "value": "[1, 1, 1]"}, {"label": "Length unit", "value": "µm"},
            {"label": "Grain entries", "value": "1"}, {"label": "Voxel entries", "value": "1200"},
        ])
        self.assertIn({"label": "Voxel entries", "value": "0"}, last["details"])
        self.assertIn({"label": "Time point", "value": "0"}, last["details"])
        exported = self.client.get(reverse("object_knowledge_graph", args=[record.pk])).json()
        entities = exported["@graph"]
        first_uri = entities[-2]["@id"]
        last_uri = entities[-1]["@id"]
        self.assertNotEqual(first_uri, last_uri)
        self.assertEqual([node["snapshotIndex"] for node in entities[-2:]], [0, 2])
        self.assertEqual(entities[0]["hasMicrostructureSnapshot"], [{"@id": first_uri}, {"@id": last_uri}])
        self.assertEqual(entities[-2]["displayAttributes"], first["details"])
        self.assertEqual(entities[2]["@type"], "GeometryOrigin")
        self.assertEqual(entities[-1]["@type"], "MicrostructureSnapshot")
        self.assertNotIn("Voxel-only sentinel", json.dumps(exported))
        record.refresh_from_db()
        self.assertEqual(record.data, raw)

    def test_missing_and_malformed_inputs_keep_graph_summary_grounded(self):
        data = {"origin": {"note": "unspecified tool"}, "microstructure": [
            {}, [], {"time_point": False, "microstructure_state_id": {"guessed": True},
                     "grid": {"status": "unknown", "grid_size": [1, 2, 0],
                              "grid_spacing": [True, 1, 2]},
                     "voxels": {"count": 100}, "grains": [None, "bad record"]},
            {"time_point": 2, "grid": {"grid_size": [1, 2, 3]}},
        ]}
        nodes = build_relationship_graph(metadata_view(data), [])["nodes"]
        self.assertEqual([node["field_path"] for node in nodes], ["$", "microstructure[2]", "microstructure[3]"])
        self.assertFalse(nodes[1]["details"])
        self.assertEqual(nodes[2]["details"], [
            {"label": "Time point", "value": "2"}, {"label": "Grid size", "value": "[1, 2, 3]"},
        ])
        for malformed in (None, {}, {"grid": {}}, "voxel-file"):
            with self.subTest(malformed=malformed):
                graph = build_relationship_graph(metadata_view({"microstructure": malformed}), [])
                self.assertEqual(graph["count"], 0)

    def test_new_context_keeps_existing_node_and_legacy_links(self):
        data = {"title": "Geometry", "software": "A", "phase": [{"phase_name": "Al"}],
                "job": {"name": "Run"}, "mechanical_BC": [{"loading_type": "force"}]}
        previous = build_relationship_graph(metadata_view(data), [])["nodes"]
        data["origin"] = {"input_path": "relative/geometry"}
        data["microstructure"] = [{"time_point": 1}] * 100
        graph = build_relationship_graph(metadata_view(data), [])
        nodes = graph["nodes"]
        self.assertEqual([(node["id"], node["legacy_id"]) for node in nodes[:len(previous)]],
                         [(node["id"], node["legacy_id"]) for node in previous])
        self.assertEqual(len(nodes), len(previous) + 101)
        self.assertEqual(len({node["id"] for node in nodes}), len(nodes))
        self.assertEqual(len(graph["edges"]), len(nodes) - 1)
