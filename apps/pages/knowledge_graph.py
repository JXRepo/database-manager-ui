"""Export an accessible object's relationship graph with its complete ordered series"""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.dyn_api.metadata_compat import metadata_view
from .detail_relationships import build_relationship_graph
from .research_collections import accessible_objects
from .views import _graph_plot_variables


@login_required
@require_GET
def object_knowledge_graph(request, pk):
    """Download the selected object's formal node types, attributes and directed links"""
    obj = get_object_or_404(accessible_objects(request.user).only("data"), pk=pk)
    sample_sources = {}
    metadata = metadata_view(obj.data, sample_sources=sample_sources)
    variables = _graph_plot_variables(metadata)
    graph = build_relationship_graph(metadata, variables, original=obj.data)
    supplied = {var["field_parts"]: var["values"] for var in variables if not var.get("calculated")}
    calculated = {var["key"]: var["values"] for var in variables if var.get("calculated")}

    record_uri = request.build_absolute_uri(reverse("json_data_detail", args=[pk]))
    vocabulary = request.build_absolute_uri(reverse("graph_vocabulary")) + "#"
    entities = {}
    for node in graph["nodes"]:
        uri = record_uri if node["kind"] == "record" else record_uri + "#" + node["id"]
        entity = {"@id": uri, "@type": node["node_type"].term, "label": node["label"]}
        if node["field_path"]:
            entity["fieldPath"] = node["field_path"]
        if node["details"]:
            entity["displayAttributes"] = node["details"]
        if node["kind"] == "snapshot":
            entity["snapshotIndex"] = node["snapshot_index"]
        if node["kind"] == "series":
            if node["calculated"]:
                samples = calculated[node["series_key"]]
                entity["inputPaths"] = node["input_paths"]
            else:
                parts = node["field_parts"]
                samples = sample_sources.get(parts, supplied[parts])
                if samples is not supplied[parts] and any(isinstance(item, list) for item in samples):
                    # Preserve a wrapped legacy value as one RDF list item.
                    samples = [{"@value": item, "@type": "@json"} if isinstance(item, list) else item
                               for item in samples]
            entity["samples"] = samples
            entity["sampleCount"] = len(samples)
            if node["recorded_unit"]:
                entity["unit"] = node["recorded_unit"]
        entities[node["id"]] = entity
        if node["parent"]:
            entities[node["parent"]].setdefault(node["predicate"], []).append({"@id": uri})

    response = JsonResponse({
        "@context": {
            "@version": 1.1, "@vocab": vocabulary,
            "dcterms": "http://purl.org/dc/terms/", "dcmitype": "http://purl.org/dc/dcmitype/",
            "label": "http://www.w3.org/2000/01/rdf-schema#label",
            "displayAttributes": {"@type": "@json"}, "samples": {"@container": "@list"},
            "inputPaths": {"@container": "@list"},
        },
        "@graph": list(entities.values()),
    }, content_type="application/ld+json", json_dumps_params={"ensure_ascii": False, "allow_nan": False})
    response["Content-Disposition"] = f'attachment; filename="object-{pk}-graph.jsonld"'
    response["Cache-Control"] = "private, no-store"
    return response
