import json

from django.test import SimpleTestCase

from apps.dyn_api.metadata_compat import metadata_view

from .detail_relationships import build_relationship_graph
from .views import _extract_plot_variables, _graph_plot_variables


class GraphSeriesTests(SimpleTestCase):
    """Keep ordered mechanical samples on one dataset node per available series"""

    def graph(self, data):
        metadata = metadata_view(data)
        variables = _extract_plot_variables(metadata, units=metadata.get("units", {}))
        return build_relationship_graph(metadata, variables)

    def test_graph_scans_only_mechanical_result_groups_for_series(self):
        samples = ["0.000", "2.50"]
        sources = {}
        metadata = metadata_view({
            "Stress": {"Stress 11": samples},
            "microstructure": [{"voxels": [{"centroid_coordinates": [0, 0, 0], "strain_local": [3, 5]}]}],
        }, sample_sources=sources)
        self.assertEqual(sources, {("stress", "stress_11"): samples})
        self.assertEqual([var["key"] for var in _graph_plot_variables(metadata)], ["stress.stress_11"])
        self.assertIn("microstructure[0].voxels[0].strain_local",
                      [var["key"] for var in _extract_plot_variables(metadata)])

    def test_strain_without_stress_has_bounded_ordered_attributes_and_recorded_unit(self):
        samples = [0, 0.0000023, 0.125, -0.5, 0] + list(range(5000, 9000))
        data = {"Total Strain": [{"Strain 11": samples}], "Units": {"Strain": 1}}
        graph = self.graph(data)
        series, = [node for node in graph["nodes"] if node["kind"] == "series"]
        self.assertEqual(series["id"], "relationship-series-total_strain-strain_11")
        self.assertEqual(series["parent"], "relationship-total_strain")
        self.assertEqual(series["relation"], "Has supplied series")
        self.assertEqual(series["field_parts"], ("total_strain", "strain_11"))
        self.assertEqual(series["field_path"], "total_strain.strain_11")
        self.assertFalse(series["calculated"])
        details = {item["label"]: item["value"] for item in series["details"]}
        self.assertEqual(details["Samples"], "4005")
        self.assertEqual(details["Recorded unit"], "1")
        self.assertEqual(details["Sample values"], "[0, 2.3e-06, 0.125, -0.5, 0] (first 5 of 4005)")
        self.assertNotIn("8999", json.dumps(graph))
        self.assertEqual(len(graph["nodes"]), 3)

    def test_calculated_series_keeps_inputs_and_yields_to_supplied_equivalent(self):
        components = ("11", "22", "33", "12", "13", "23")
        stress = {f"stress_{component}": [0, 0, 0, 0] for component in components}
        stress["stress_11"] = [5, -2, 4]
        data = {"stress": stress, "units": {"Stress": "MPa"}}
        key = "stress.equivalent_stress"

        def equivalent():
            return next(node for node in self.graph(data)["nodes"] if node.get("series_key") == key)

        derived = equivalent()
        self.assertTrue(derived["calculated"])
        self.assertFalse(derived["field_path"])
        self.assertEqual(derived["relation"], "Has calculated series")
        self.assertEqual(derived["input_paths"], [f"stress.stress_{component}" for component in components])
        self.assertIn({"label": "Samples", "value": "3"}, derived["details"])
        self.assertIn({"label": "Sample values", "value": "[5.0, 2.0, 4.0]"}, derived["details"])
        stress["equivalent_stress"] = [17, 0, 17, -10]
        supplied = equivalent()
        self.assertEqual(supplied["id"], derived["id"])
        self.assertFalse(supplied["calculated"])
        self.assertEqual(supplied["input_paths"], [])
        self.assertIn({"label": "Sample values", "value": "[17, 0, 17, -10]"}, supplied["details"])
        stress["equivalent_stress"] = []
        self.assertNotIn(key, [node.get("series_key") for node in self.graph(data)["nodes"]])

    def test_extra_fields_use_unambiguous_paths_and_leave_legacy_anchors_intact(self):
        graph = self.graph({
            "stress": {"extra.space": [{"stress_a": [1]}], "extra": {"space": [{"stress_a": [2]}]}},
            "stress.outside": {"stress_11": [4]},
            "mechanical_BC": [{"loading_type": "force"}],
        })
        nodes = graph["nodes"]
        series = [node for node in nodes if node["kind"] == "series"]
        self.assertEqual([node["field_parts"] for node in series], [
            ("stress", "extra.space", 0, "stress_a"), ("stress", "extra", "space", 0, "stress_a"),
        ])
        self.assertEqual([node["field_path"] for node in series], [
            'stress["extra.space"][0].stress_a', "stress.extra.space[0].stress_a",
        ])
        self.assertEqual(len({node["id"] for node in series}), 2)
        loading = next(node for node in nodes if node["kind"] == "loading")
        self.assertEqual(loading["legacy_id"], "relationship-2")
        self.assertTrue(all(node["x"] > loading["x"] for node in series))
