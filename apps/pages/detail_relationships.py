"""
Describe one data object's supplied metadata as an explorable relationship graph
"""

import json
import math
from hashlib import sha256
from itertools import islice

from apps.dyn_api.metadata_compat import MECHANICAL_RESULT_GROUPS, field_name, field_value, unwrap_single_value
from apps.dyn_api.required_schema import is_empty
from .graph_vocabulary import NODE_TYPES, RELATIONS


def _text(value):
    """
    Join textual descriptions without turning containers or IDs into names

    Parameters
    ----------
    value : object
        A recognized descriptive field.

    Returns
    -------
    str
        Supplied text in its original order, or an empty string.
    """
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        descriptions = []
        for item in value:
            text = _text(item)
            if text:
                descriptions.append(text)
        return "; ".join(descriptions)
    return ""


def _details(data, fields):
    """
    Format a few supplied fields for a node's information panel

    Parameters
    ----------
    data : dict
        Metadata at the node's own schema parent.
    fields : tuple
        Field names and their visible labels.

    Returns
    -------
    list of dict
        Labels and complete values, including numeric zero.
    """
    details = []
    for field, label in fields:
        value = data.get(field)
        if not is_empty(value):
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            details.append({"label": label, "value": text})
    return details


def _summary(value):
    """
    Summarize containers without copying large parameter or orientation arrays

    Parameters
    ----------
    value : object
        A supplied parameter value.

    Returns
    -------
    str
        A complete scalar, small flat container or explicitly labelled summary.
    """
    if isinstance(value, (dict, list)):
        values = value.values() if isinstance(value, dict) else value
        if len(value) > 8 or any(isinstance(item, (dict, list)) for item in values):
            unit = "fields" if isinstance(value, dict) else "items"
            return f"{len(value)} {unit} · View data details for all values"
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _add_node(nodes, kind, label, parent="", relation="", details=(), key=None, field_path=""):
    """
    Append a node with a local identity and a complete accessible label

    Parameters
    ----------
    nodes : list of dict
        Nodes belonging only to this data object.
    kind : str
        Visible category and styling key.
    label : str
        Full label, retained alongside its compact diagram text.
    parent : str, optional
        Local ID of the node that supplies this relationship.
    relation : str, optional
        Predicate identifier from the graph vocabulary.
    details : sequence, optional
        Additional supplied metadata or output summaries.
    key : str, optional
        Stable field and entry identity for shareable links within the record.
    field_path : str, optional
        Source field in the metadata compatibility view.

    Returns
    -------
    dict
        The appended node.
    """
    node = {
        "id": f"relationship-{key or kind}", "kind": kind, "label": label,
        "parent": parent, "relation": RELATIONS[relation].label if relation else "", "details": list(details),
        "predicate": relation, "relation_def": RELATIONS.get(relation),
        "node_type": NODE_TYPES[kind], "field_path": field_path,
        "connections": [], "legacy_id": f"relationship-{len(nodes)}",
        "category": NODE_TYPES[kind].label,
    }
    nodes.append(node)
    return node


def _geometry(nodes, detailed):
    """
    Arrange cards without overlaps and connect each incoming relationship header

    Parameters
    ----------
    nodes : list of dict
        Nodes with parent IDs and supplied preview fields.
    detailed : bool
        Whether cards include their supplied field previews.

    Returns
    -------
    dict
        Positions and paths for one view, without duplicating metadata.
    """
    node_width = 232
    gap = 24
    heights = {}
    for node in nodes:
        heights[node["id"]] = 88 + len(node["preview"]) * 28 if detailed and node["preview"] else 80
    left = []
    branches = []
    children = {}
    for node in nodes[1:]:
        if node["kind"] in ("creator", "software", "geometry_origin", "reference"):
            left.append(node)
        elif node["parent"] != nodes[0]["id"]:
            children.setdefault(node["parent"], []).append(node)
        else:
            branches.append(node)

    positions = {}
    cursor = 0
    for node in branches:
        siblings = children.get(node["id"], [])
        child_span = sum(heights[child["id"]] for child in siblings) + max(0, len(siblings) - 1) * gap
        span = max(heights[node["id"]], child_span)
        positions[node["id"]] = {"x": 612, "y": cursor + (span - heights[node["id"]]) // 2}
        child_cursor = cursor + (span - child_span) // 2
        for child in siblings:
            positions[child["id"]] = {"x": 908, "y": child_cursor}
            child_cursor += heights[child["id"]] + gap
        cursor += span + gap

    branch_span = max(0, cursor - gap)
    left_span = sum(heights[node["id"]] for node in left) + max(0, len(left) - 1) * gap
    height = max(220, branch_span, left_span, heights[nodes[0]["id"]]) + 40
    for position in positions.values():
        position["y"] += (height - branch_span) // 2
    left_cursor = (height - left_span) // 2
    for node in left:
        positions[node["id"]] = {"x": 20, "y": left_cursor}
        left_cursor += heights[node["id"]] + gap
    positions[nodes[0]["id"]] = {"x": 316, "y": (height - heights[nodes[0]["id"]]) // 2}
    for node_id, position in positions.items():
        position["height"] = heights[node_id]

    paths = []
    for node in nodes[1:]:
        parent = positions[node["parent"]]
        child = positions[node["id"]]
        parent_x = parent["x"] + (node_width if child["x"] > parent["x"] else 0)
        node_x = child["x"] + (0 if child["x"] > parent["x"] else node_width)
        middle = (parent_x + node_x) // 2
        parent_y = parent["y"] + parent["height"] // 2
        node_y = child["y"] + 14
        paths.append(f"M {parent_x} {parent_y} C {middle} {parent_y}, {middle} {node_y}, {node_x} {node_y}")
    return {"width": 1160 if children else 864, "height": height,
            "positions": positions, "paths": paths}


def _layout(nodes, view):
    """
    Prepare compact and detailed views of the same nodes and relationships

    Parameters
    ----------
    nodes : list of dict
        Nodes with their complete inspector details.
    view : str
        Initial compact or detailed view for ordinary HTML navigation.

    Returns
    -------
    dict
        Graph metadata with shared geometry for native and interactive views.
    """
    for node in nodes:
        details = [item for item in node["details"] if item["label"] != "Model family"]
        if node["kind"] == "model":
            details.sort(key=lambda item: item["label"].casefold() not in {"recorded model units", "units"})
        node["preview"] = details[:3]
        node["preview_height"] = len(node["preview"]) * 28
    layouts = {"compact": _geometry(nodes, False), "detailed": _geometry(nodes, True)}
    layout = layouts[view]
    for node in nodes:
        node.update(layout["positions"][node["id"]])
    by_id = {node["id"]: node for node in nodes}
    edges = []
    for index, node in enumerate(nodes[1:]):
        parent = by_id[node["parent"]]
        edges.append({
            "source": parent["id"], "target": node["id"],
            "predicate": node["predicate"],
            "origin": "Calculated" if node.get("calculated") else "Recorded",
            "label": f'{parent["label"]} → {node["relation"]} → {node["label"]}',
            "path": layout["paths"][index],
        })
        node["parent_label"] = parent["label"]
        parent["connections"].append({"id": node["id"], "label": node["label"],
                                      "relation": node["relation"], "direction": "Outgoing"})
        node["connections"].append({"id": parent["id"], "label": parent["label"],
                                    "relation": node["relation"], "direction": "Incoming"})
    categories = {}
    for node in nodes:
        category = categories.setdefault(node["kind"], {"kind": node["kind"],
                                                       "label": node["category"], "count": 0})
        category["count"] += 1
    return {"nodes": nodes, "edges": edges, "width": layout["width"], "height": layout["height"],
            "node_width": 232, "count": len(nodes) - 1, "categories": list(categories.values()),
            "layouts": layouts, "view": view}


def _add_series_node(nodes, parent, variable, unit):
    """Represent one result array as a dataset with ordered sample attributes"""
    parts = variable["field_parts"]
    field = variable["short_label"]
    field_path = parts[0]
    for part in parts[1:]:
        if isinstance(part, str) and part.isidentifier():
            field_path += f".{part}"
        else:
            field_path += f"[{json.dumps(part, ensure_ascii=False)}]"
    if len(parts) == 2 and field.isascii() and field.replace("_", "").isalnum() and len(field) <= 80:
        key = f"series-{parts[0]}-{field}"
    else:
        # Extra fields may contain punctuation, Unicode, or nested paths.
        encoded_path = json.dumps(parts, ensure_ascii=True).encode("ascii")
        key = f"series-path-{sha256(encoded_path).hexdigest()}"
    calculated = bool(variable.get("calculated"))
    values = variable["values"]
    preview = json.dumps(values[:5], ensure_ascii=False)
    if len(values) > 5:
        preview = f"{preview} (first 5 of {len(values)})"
    details = [
        {"label": "Samples", "value": str(len(values))},
        {"label": "Origin", "value": "Calculated" if calculated else "Supplied"},
    ]
    if unit:
        details.append({"label": "Recorded unit", "value": unit})
    details.append({"label": "Sample values", "value": preview})
    node = _add_node(
        nodes, "series", field, parent["id"],
        "hasCalculatedSeries" if calculated else "hasSuppliedSeries", details, key=key,
        field_path="" if calculated else field_path,
    )
    node.update(series_key=variable["key"], calculated=calculated, sample_count=len(values), recorded_unit=unit,
                field_parts=() if calculated else parts, input_paths=variable.get("input_paths", []))


def _recorded_snapshot_field(parent, name):
    """Read the first matching source field in compatibility-view order, before numeric conversion"""
    parent = unwrap_single_value(parent)
    if isinstance(parent, dict):
        expected = field_name(name)
        return next((value for key, value in parent.items() if field_name(key) == expected), None)
    return None


def _finite_number(value):
    """Recognize finite JSON numbers, retaining arbitrary-size integers"""
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _snapshot_unit(units, name):
    """Read an unambiguous unit explicitly recorded for a snapshot quantity"""
    if not isinstance(units, dict):
        return ""
    values = [unwrap_single_value(unit) for key, unit in units.items() if field_name(key) == field_name(name)]
    if values and isinstance(values[0], str) and all(unit == values[0] for unit in values):
        return values[0].strip()
    return ""


def _snapshot_details(snapshot, original, time_unit, length_unit):
    """Summarize one supplied snapshot without copying its spatial records"""
    details = []
    state_id = snapshot.get("microstructure_state_id")
    if isinstance(state_id, str) and state_id.strip():
        details.append({"label": "State ID", "value": state_id})
    time_point = snapshot.get("time_point")
    if _finite_number(time_point) and time_point >= 0:
        recorded = unwrap_single_value(_recorded_snapshot_field(original, "time_point"))
        details.append({"label": "Time point", "value": _summary(time_point if recorded is None else recorded)})
        if time_unit:
            details.append({"label": "Time unit", "value": time_unit})

    grid = snapshot.get("grid")
    if isinstance(grid, dict):
        if grid.get("status") in ("undeformed", "deformed"):
            details.append({"label": "Grid status", "value": grid["status"]})
        original_grid = _recorded_snapshot_field(original, "grid")
        grid_lengths = []
        for field, label in (("grid_size", "Grid size"), ("grid_spacing", "Grid spacing")):
            values = grid.get(field)
            if (isinstance(values, list) and len(values) == 3
                    and all(_finite_number(value) and value > 0 for value in values)):
                recorded = _recorded_snapshot_field(original_grid, field)
                if isinstance(recorded, list) and len(recorded) == 3:
                    values = [unwrap_single_value(value) for value in recorded]
                grid_lengths.append({"label": label, "value": _summary(values)})
        details.extend(grid_lengths)
        if grid_lengths and length_unit:
            details.append({"label": "Length unit", "value": length_unit})

    for field, label in (("grains", "Grain entries"), ("voxels", "Voxel entries")):
        entries = snapshot.get(field)
        if isinstance(entries, list) and all(isinstance(entry, dict) for entry in entries):
            details.append({"label": label, "value": str(len(entries))})
    return details


def _add_spatial_context(nodes, root, metadata, original):
    """Attach the recorded geometry origin and each supplied microstructure snapshot"""
    origin = metadata.get("origin")
    if isinstance(origin, dict):
        fields = (
            ("software", "Software"), ("software_version", "Software version"),
            ("system", "System"), ("system_version", "System version"),
            ("input_path", "Input path"), ("results_path", "Results path"),
        )
        details = []
        for field, label in fields:
            value = origin.get(field)
            if (isinstance(value, str) and value.strip()) or _finite_number(value) or (
                    isinstance(value, list) and value and all(isinstance(item, str) for item in value)):
                details.append({"label": label, "value": _summary(value)})
        if details:
            software = origin.get("software")
            label = software.strip() if isinstance(software, str) and software.strip() else "Geometry origin"
            _add_node(nodes, "geometry_origin", label, root["id"], "hasGeometryOrigin", details,
                      key="geometry-origin", field_path="origin")

    snapshots = metadata.get("microstructure")
    if not isinstance(snapshots, list) or not snapshots:
        return
    sources = _recorded_snapshot_field(original, "microstructure")
    if not isinstance(sources, list) or len(sources) != len(snapshots):
        sources = snapshots
    time_unit = _snapshot_unit(metadata.get("units"), "Time")
    length_unit = _snapshot_unit(metadata.get("units"), "Length")
    for index, snapshot in enumerate(snapshots):
        if not isinstance(snapshot, dict) or not snapshot:
            continue
        details = _snapshot_details(snapshot, sources[index], time_unit, length_unit)
        node = _add_node(nodes, "snapshot", f"Snapshot {index + 1}", root["id"], "hasMicrostructureSnapshot",
                         details, key=f"snapshot-{index}", field_path=f"microstructure[{index}]")
        node["snapshot_index"] = index


def _unmapped_results(metadata, variables):
    """Preview unrecognized mechanical fields without assigning physical meaning"""
    plotted = {variable["field_parts"][:2] for variable in variables if not variable.get("calculated")}
    for group in MECHANICAL_RESULT_GROUPS:
        fields = metadata.get(group)
        if not isinstance(fields, dict):
            continue
        for key, value in fields.items():
            if (group, key) in plotted or is_empty(value):
                continue
            path = f"{group}.{key}" if key.isidentifier() else f"{group}[{json.dumps(key, ensure_ascii=False)}]"
            if isinstance(value, list):
                preview = _summary(value[:5])
                if len(value) > 5:
                    preview += f" (first 5 of {len(value)})"
            else:
                preview = _summary(value)
            yield {"path": path, "preview": preview[:240] + ("…" if len(preview) > 240 else "")}


def build_relationship_graph(metadata, plot_variables, view="compact", *, original=None):
    """
    Build a read only graph from the detail page's existing compatibility view

    Relationships stay within one record and models stay under their own phase.
    Output summaries reuse available curves without retaining their sample arrays.

    Parameters
    ----------
    metadata : dict
        The shared metadata compatibility view for an accessible record.
    plot_variables : list of dict
        Supplied and calculated series already prepared by the detail page.
    view : str, optional
        Initial compact or detailed card presentation.
    original : dict, optional
        Stored record used to retain the supplied precision of snapshot quantities.

    Returns
    -------
    dict
        Template ready graph with complete labels and local relationships.
    """
    nodes = []
    root = _add_node(
        nodes, "record", _text(metadata.get("title")) or _text(metadata.get("identifier")) or "Data object",
        details=_details(metadata, (("identifier", "Identifier"), ("date", "Date"),
                                   ("description", "Description"), ("rights", "Rights"),
                                   ("user", "User"))), field_path="$",
    )
    extra_names = []
    for field, relation in (("creator", "dcterms:creator"), ("software", "usesSoftware")):
        value = metadata.get(field)
        entries = value if isinstance(value, list) else [value]
        named = [(index, name.strip()) for index, name in enumerate(entries) if isinstance(name, str) and name.strip()]
        fields = (("software_version", "Recorded versions"),) if field == "software" else (
            ("creator_affiliation", "Recorded affiliations"), ("creator_ORCID", "Recorded ORCIDs"),
        )
        details = _details(metadata, fields)
        if len(named) != 1:
            root["details"].extend(details)
        for position, (index, label) in enumerate(named):
            path = f"{field}[{index}]" if isinstance(value, list) else field
            if position:
                extra_names.append((field, label, relation, f"{field}-{index}", path))
            else:
                _add_node(nodes, field, label, root["id"], relation, details if len(named) == 1 else (), field_path=path)

    phases = metadata.get("phase", [])
    if not isinstance(phases, list):
        phases = [phases]
    for index, phase in enumerate(phases):
        phase_path = f"phase[{index}]" if isinstance(metadata.get("phase"), list) else "phase"
        if isinstance(phase, str) and phase.strip():
            _add_node(nodes, "phase", phase.strip(), root["id"], "hasPhase", key=f"phase-{index}", field_path=phase_path)
            continue
        if not isinstance(phase, dict) or not phase:
            continue
        label = _text(phase.get("phase_name"))
        for legacy in ("phase_identifier", "name", "identifier"):
            if not label:
                label = _text(field_value(phase, legacy))
        phase_node = _add_node(
            nodes, "phase", label or f"Phase {index + 1}", root["id"], "hasPhase",
            _details(phase, (("phase_id", "Phase ID"), ("lattice_structure", "Lattice structure"),
                             ("volume_fraction", "Volume fraction"))), key=f"phase-{index}", field_path=phase_path,
        )
        orientation = phase.get("orientation")
        if isinstance(orientation, dict):
            phase_node["details"].extend(_details(orientation, (
                ("texture_type", "Texture"),
                ("frame", "Orientation frame"), ("rotation_type", "Rotation type"),
                ("orientation_identifier", "Orientation identifier"),
            )))
            grains = [(name, unwrap_single_value(value)) for name, value in orientation.items()
                      if field_name(name) in {"graincount", "grainnumber"} and not is_empty(value)]
            phase_node["details"].extend({
                "label": "Grain number" if len(grains) == 1 else f"Grain number · {name}",
                "value": _summary(value),
            } for name, value in grains)
        models = phase.get("constitutive_model", [])
        if not isinstance(models, list):
            models = [models]
        for model_index, model in enumerate(models):
            if not isinstance(model, dict):
                continue
            for family in ("elastic", "plastic", "damage"):
                label = _text(model.get(f"{family}_model_name"))
                if not label:
                    continue
                if family == "plastic" and label.casefold() == "no plasticity in this elastic reference":
                    phase_node["details"].append({"label": "Plasticity", "value": label})
                    continue
                details = [{"label": "Model family", "value": family.capitalize()}]
                if not is_empty(model.get("units")):
                    details.append({"label": "Recorded model units", "value": _summary(model["units"])})
                parameters = model.get(f"{family}_parameters")
                if isinstance(parameters, dict):
                    details.extend({"label": name, "value": _summary(value)}
                                   for name, value in islice(parameters.items(), 20))
                    if len(parameters) > 20:
                        details.append({"label": "More parameters", "value":
                                        f"{len(parameters) - 20} fields · View data details for all values"})
                elif not is_empty(parameters):
                    details.append({"label": "Parameters", "value": _summary(parameters)})
                model_path = f"{phase_path}.constitutive_model"
                if isinstance(phase["constitutive_model"], list):
                    model_path += f"[{model_index}]"
                _add_node(nodes, "model", label, phase_node["id"], f"uses{family.title()}Model", details,
                          key=f"phase-{index}-model-{model_index}-{family}", field_path=f"{model_path}.{family}_model_name")

    series_nodes = []
    units = metadata.get("units")
    for group, label in (("stress", "Stress"), ("total_strain", "Total strain"),
                         ("plastic_strain", "Plastic strain")):
        series = [variable for variable in plot_variables if variable["field_parts"][0] == group]
        if not series:
            continue
        output = _add_node(nodes, "output", label, root["id"], "containsResults", key=group,
                           field_path=group)
        for variable in series:
            unit_field = "Stress" if variable["kind"] == "stress" else "Strain"
            supplied_unit = units.get(unit_field) if isinstance(units, dict) else None
            unit = _summary(supplied_unit) if not is_empty(supplied_unit) else ""
            count = len(variable["values"])
            summary = f"{count} sample{'s' if count != 1 else ''}"
            if unit:
                summary += f" · {unit}"
            summary += " · Calculated" if variable.get("calculated") else " · Supplied"
            output["details"].append({"label": variable["short_label"], "value": summary})
            series_nodes.append((output, variable, unit))

    conditions = metadata.get("mechanical_BC", [])
    if not isinstance(conditions, list):
        conditions = [conditions]
    for index, condition in enumerate(conditions):
        if not isinstance(condition, dict) or is_empty(condition):
            continue
        label = " · ".join(filter(None, (_text(condition.get("loading_type")),
                                         _text(condition.get("loading_mode")))))
        details = _details(condition, (("loading_type", "Loading type"), ("loading_mode", "Loading mode")))
        for field, name in (("vertex_list", "Vertices"), ("constraints", "Constraints")):
            if not is_empty(condition.get(field)):
                details.append({"label": name, "value": _summary(condition[field])})
        loads = condition.get("applied_load")
        if not is_empty(loads):
            details.append({"label": "Load records", "value": str(len(loads) if isinstance(loads, list) else 1)})
        condition_path = f"mechanical_BC[{index}]" if isinstance(metadata.get("mechanical_BC"), list) else "mechanical_BC"
        _add_node(nodes, "loading", label or f"Loading condition {index + 1}", root["id"],
                  "hasLoadingCondition", details, key=f"loading-{index}", field_path=condition_path)
    for field, label, relation, key, path in extra_names:
        _add_node(nodes, field, label, root["id"], relation, key=key, field_path=path)

    jobs = metadata.get("job")
    for index, job in enumerate(jobs if isinstance(jobs, list) else [jobs]):
        if not isinstance(job, (dict, str)) or is_empty(job):
            continue
        path = f"job[{index}]" if isinstance(jobs, list) else "job"
        details = []
        if isinstance(job, dict):
            label = _text(job.get("job_name")) or _text(job.get("name")) or f"Job {index + 1}"
            details = [{"label": key, "value": _summary(value)} for key, value in job.items() if not is_empty(value)]
        else:
            label = job.strip()
        _add_node(nodes, "job", label, root["id"], "hasJob", details, key=f"job-{index}", field_path=path)
    # Append series after existing nodes so old numeric bookmarks keep their targets.
    for parent, variable, unit in series_nodes:
        _add_series_node(nodes, parent, variable, unit)
    _add_spatial_context(nodes, root, metadata, original)
    references = metadata.get("relation")
    for index, value in enumerate(references if isinstance(references, list) else [references]):
        if isinstance(value, str) and value.strip():
            path = f"relation[{index}]" if isinstance(references, list) else "relation"
            _add_node(nodes, "reference", value.strip(), root["id"], "hasReference",
                      key=f"reference-{index}", field_path=path)

    inputs = {n["field_path"]: n["id"] for n in nodes if n["kind"] == "series" and n["field_path"]}
    for node in nodes:
        if node.get("calculated"):
            node["input_nodes"] = [{"path": path, "id": inputs[path]}
                                   for path in node["input_paths"] if path in inputs]
    graph = _layout(nodes, view)
    unmapped = list(islice(_unmapped_results(metadata, plot_variables), 21))
    graph.update(unmapped=unmapped[:20], more_unmapped=len(unmapped) > 20,
                 has_calculations=any(node.get("calculated") for node in nodes))
    return graph
