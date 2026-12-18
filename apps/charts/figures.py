"""Bounded input for standalone figures, from the already scoped dashboard"""


def _fields(rows, *keys):
    return [{key: row[key] for key in keys} for row in rows]


def chart_figures(context):
    """Reuse the visible slices and decimal scale without labels from other pages or source links"""
    figures = {
        "results": {"rows": _fields(context["coverage_rows"], "count", "percent_label")},
    }
    for key in ("phase", "models", "software", "texture", "loading"):
        fields = {
            "phase": ("label", "count", "matched"),
            "models": ("display_label", "family", "count"),
            "loading": ("type", "mode", "count"),
        }.get(key, ("label", "count"))
        if key == "loading":
            category = context["loading_matrix"]
            plot = context["loading_plot"]
            columns = len(plot["modes"])
            if not columns:
                continue
            cells = [cell["count"] for cell in plot["cells"]]
            spec = {"categories": len(category["pairs"]), "objects": category["available"]}
            figures[key] = {
                **spec, "x": [item["label"] for item in plot["modes"]],
                "y": [item["label"] for item in plot["types"]],
                "counts": [cells[i:i + columns] for i in range(0, len(cells), columns)],
            }
        else:
            prefix = "model" if key == "models" else key
            category = context[prefix + "_category"]
            if not category["rows"]:
                continue
            spec = {"categories": len(category["rows"]), "objects": category["available"]}
            figures[key] = {**spec, "rows": _fields(context[prefix + "_plot"]["rows"], *fields)}
        if more := category.get("more"):
            figures[more["id"]] = {**spec, "rows": _fields(more["rows"], *fields),
                                   "start": more["start"], "end": more["end"], "additional": more["total"]}

    for item in context["primary_distributions"]:
        if not item["observation_count"]:
            continue
        spec = {"objects": item["object_count"], "observations": item["observation_count"],
                "constant": item["constant"]}
        if item["key"] == "temperature":
            spec.update(offset=item["offset"], median=item["median"],
                        bins=_fields(item["bins"], "low", "high", "display_low", "display_high",
                                     "inclusive", "count"))
        else:
            box = item["box_plot"]
            spec.update(offset=box["offset"], ticks=_fields(box["ticks"], "position", "label"),
                        values=[str(value) for value in box["values"]],
                        positions=box["positions"], detail_fraction=box["detail_fraction"])
        figures[item["key"]] = spec
    return figures
