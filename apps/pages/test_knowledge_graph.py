from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import JSONData


class KnowledgeGraphExportTests(TestCase):
    """Verify the downloadable graph through its permission-checked object URL"""

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="kg-owner")
        cls.viewer = User.objects.create_user(username="kg-viewer")
        cls.data = {
            "title": "Mixed precision", "creator": "https://example.org/a",
            "Total Strain": [{"Strain 11": ["0.000000000000000000010", [["+1.2000"]], 0, "-0.0"]}],
            "Units": {"Strain": 1},
            "stress": {
                "key.with.dot": {"stress_extra": [3.25]},
                "key": {"with": {"dot": {"stress_extra": [7]}}},
            },
        }
        cls.obj = JSONData.objects.create(owner=cls.owner, data=cls.data)
        cls.url = reverse("object_knowledge_graph", args=[cls.obj.pk])

    def test_graph_uses_application_identifiers_and_complete_ordered_attributes(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/ld+json")
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertEqual(response["Cache-Control"], "private, no-store")
        document = response.json()
        context = document["@context"]
        self.assertEqual(context["@vocab"], "http://testserver" + reverse("graph_vocabulary") + "#")
        self.assertEqual(context["samples"]["@container"], "@list")
        entities = document["@graph"]
        record_uri = "http://testserver" + reverse("json_data_detail", args=[self.obj.pk])
        self.assertEqual(entities[0]["@id"], record_uri)
        self.assertEqual(entities[0]["@type"], "dcmitype:Dataset")
        creator = next(node for node in entities if node["@type"] == "dcterms:Agent")
        self.assertEqual(creator["label"], self.data["creator"])
        self.assertEqual(entities[0]["dcterms:creator"], [{"@id": creator["@id"]}])
        self.assertTrue(all(node["@id"].startswith(record_uri + "#") for node in entities[1:]))
        strain = next(node for node in entities if node["label"] == "strain_11")
        self.assertEqual(strain["samples"], ["0.000000000000000000010",
                                            {"@type": "@json", "@value": [["+1.2000"]]}, 0, "-0.0"])
        self.assertEqual((strain["sampleCount"], strain["unit"]), (4, "1"))
        self.assertEqual(strain["fieldPath"], "total_strain.strain_11")
        group = next(node for node in entities if node.get("fieldPath") == "total_strain")
        self.assertEqual(group["hasSuppliedSeries"], [{"@id": strain["@id"]}])
        extra = {node["fieldPath"]: node for node in entities if node["label"] == "stress_extra"}
        self.assertEqual(extra['stress["key.with.dot"].stress_extra']["samples"], [3.25])
        self.assertEqual(extra["stress.key.with.dot.stress_extra"]["samples"], [7])
        self.assertNotEqual(*[node["@id"] for node in extra.values()])
        self.obj.refresh_from_db()
        self.assertEqual(self.obj.data, self.data)

    def test_calculated_equivalent_records_input_fields_and_yields_to_supplied_values(self):
        self.client.force_login(self.owner)
        tensor = {f"stress_{component}": [0, 0] for component in ("11", "22", "33", "12", "13", "23")}
        tensor["stress_11"] = [5, -2]
        self.obj.data = {"stress": tensor}
        self.obj.save()
        nodes = self.client.get(self.url).json()["@graph"]
        group = next(node for node in nodes if node.get("fieldPath") == "stress")
        equivalent = next(node for node in nodes if node["label"] == "equivalent_stress")
        self.assertEqual(group["hasCalculatedSeries"], [{"@id": equivalent["@id"]}])
        self.assertEqual(equivalent["samples"], [5.0, 2.0])
        self.assertEqual(equivalent["inputPaths"], [f"stress.{key}" for key in tensor])
        self.assertNotIn("fieldPath", equivalent)
        self.assertNotIn("unit", equivalent)
        tensor["equivalent_stress"] = ["2.111111111111111111", 0, 2]
        self.obj.save()
        nodes = self.client.get(self.url).json()["@graph"]
        supplied = next(node for node in nodes if node["@id"] == equivalent["@id"])
        self.assertNotIn("inputPaths", supplied)
        self.assertEqual(supplied["samples"], tensor["equivalent_stress"])

    def test_download_rechecks_public_and_explicit_share_permissions(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.obj.shared_users.add(self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.obj.shared_users.remove(self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.obj.access_type = "all"
        self.obj.save(update_fields=["access_type"])
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_vocabulary_matches_types_and_edges_shown_for_multiple_creators_and_jobs(self):
        self.obj.data = {
            "creator": ["A", "B"], "creator_affiliation": ["Lab X", "Lab Y"],
            "job": [{"name": "Load step", "user": "Analyst", "steps": 0}],
            "mechanical_BC": {"loading_type": "force"}, "phase": [{"phase_name": "Al"}],
        }
        self.obj.save()
        self.client.force_login(self.owner)
        graph_url = reverse("json_data_detail", args=[self.obj.pk])
        response = self.client.get(graph_url, {"tab": "graph"})
        self.assertContains(response, 'id="graph-field-mapping"')
        graph = response.context["relationship_graph"]
        nodes = {node["id"]: node for node in graph["nodes"]}
        creators = [node for node in nodes.values() if node["kind"] == "creator"]
        self.assertEqual([(node["label"], node["field_path"]) for node in creators], [("A", "creator[0]"), ("B", "creator[1]")])
        self.assertFalse(any(node["details"] for node in creators))
        self.assertIn("Recorded affiliations", [item["label"] for item in nodes["relationship-record"]["details"]])
        job = nodes["relationship-job-0"]
        self.assertEqual(job["field_path"], "job[0]")
        self.assertIn({"label": "user", "value": "Analyst"}, job["details"])
        self.assertEqual(nodes["relationship-loading-0"]["field_path"], "mechanical_BC")
        vocabulary_url = reverse("graph_vocabulary")
        page = self.client.get(vocabulary_url)
        definitions = self.client.get(vocabulary_url, {"format": "jsonld"}).json()
        namespace = "http://testserver" + vocabulary_url + "#"
        terms = {row["@id"]: row for row in definitions["@graph"]}
        for edge in graph["edges"]:
            key = edge["predicate"]
            self.assertContains(page, f'id="{key}"')
            if key == "dcterms:creator":
                self.assertNotIn(namespace + key, terms)
                continue
            term = terms[namespace + key]
            for part, position in (("domain", "source"), ("range", "target")):
                node_type = nodes[edge[position]]["node_type"].term
                expected = node_type if ":" in node_type else namespace + node_type
                self.assertEqual(term[f"rdfs:{part}"]["@id"], expected)
            self.assertEqual(term["rdfs:comment"], nodes[edge["target"]]["relation_def"].definition)
