"""
Render a shared statistical scope and its accessible data objects
"""

import json
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from apps.pages.models import JSONData
from .analytics import (
    CATEGORY_TITLES, COVERAGE_TITLES, GAP_TITLES, MEASURES, NOTE_DETAILS, PAIR_TITLES, RESULT_TITLES,
    distribution, in_bin, interval_label, number, phase_name, share_label, software_name,
)
from .figures import chart_figures
from .plots import bar_plot, box_plot, bubble_plot, column_plot, heatmap_plot, histogram_plot, pie_plot
from .selection import ChartSelection

SCOPES = {"public": "Public database", "mine": "My data"}
LEGACY_SCOPES = {"all", "shared"}
MULTIPLE_FILTERS = (*CATEGORY_TITLES, "result", "note", "range", "coverage", "pair", "unequal", "gap", "loading_pair")
FILTER_KEYS = (*MULTIPLE_FILTERS, "measure", "lo", "hi", "inclusive")
MATERIAL_GROUPS = ("phase", "texture")
SETUP_GROUPS = ("software", "plastic_model", "elastic_model", "loading_type", "loading_mode")
VIEW_KEYS = ("material_group", "group", "curve", "component")
LABEL_PAGE_SIZE = 24


def loading_condition(value):
    """Keep both loading labels together even if one contains punctuation"""
    try:
        pair = json.loads(value)
    except (ValueError, RecursionError):
        return None
    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(s, str) and s.strip() for s in pair):
        return None
    try:
        for label in pair:
            label.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return tuple(s.strip() for s in pair)


def chart_url(query, changes=None, objects=False):
    """
    Preserve the active scope when selecting a chart or changing a page

    Parameters
    ----------
    query : dict
        Known GET parameters.
    changes : dict, optional
        Values to replace, or None to remove.
    objects : bool, optional
        Open the separate page of matching objects.

    Returns
    -------
    str
        Local Charts URL with encoded values.
    """
    values = {key: value for key, value in query.items() if key != "page"}
    for key, value in (changes or {}).items():
        if value is None:
            values.pop(key, None)
        else:
            values[key] = value
    if objects:
        values["show"] = "objects"
    suffix = urlencode(values, doseq=True)
    return reverse("charts") + (f"?{suffix}" if suffix else "") + ("#objects" if objects else "")


def refine_url(query, key, value, *, objects=False, **changes):
    """
    Add a condition without replacing the selection used to count its bar

    Parameters
    ----------
    query : dict
        Current scope and validated conditions.
    key : str
        Repeatable filter name.
    value : str
        Additional required value.
    objects : bool
        Open the matching object list.
    **changes : str
        View preferences such as the visible numeric measure.

    Returns
    -------
    str
        Statistics URL requiring both the current and new conditions.
    """
    selected = query.get(key, [])
    if value.casefold() not in {item.casefold() for item in selected}:
        selected = [*selected, value]
    return chart_url(query, {"curve": None, "component": None, "show": None, **changes, key: selected},
                     objects=objects)


def parse_filters(params):
    """
    Validate every active selector before filtering statistical records

    Parameters
    ----------
    params : QueryDict
        Incoming GET arguments.

    Returns
    -------
    tuple
        Known parameters, errors and required numeric intervals.
    """
    keys = ("scope", "include_private", *FILTER_KEYS, *VIEW_KEYS, "page", "show")
    query = {}
    errors = []
    for key in keys:
        if key not in params:
            continue
        values = [value.strip() for value in params.getlist(key)]
        if key in MULTIPLE_FILTERS:
            query[key] = list(dict.fromkeys(values))
            if key in CATEGORY_TITLES and "" in values:
                errors.append(f"Choose a nonempty {CATEGORY_TITLES[key].lower()} label.")
        else:
            query[key] = values[0]
        if key not in MULTIPLE_FILTERS and len(values) > 1:
            errors.append(f"Choose one value for {key.replace('_', ' ')}.")
    if query.get("scope", "public") not in {*SCOPES, *LEGACY_SCOPES}:
        errors.append("Choose an available data scope.")
    if "include_private" in query and query["include_private"] not in {"0", "1"}:
        errors.append("Choose whether to include private data using 0 or 1.")
    if query.get("coverage") == ["all"]:
        query.pop("coverage")
    if "all" in query.get("coverage", []):
        errors.append("Choose one stress–strain coverage option.")
    elif any(value not in COVERAGE_TITLES for value in query.get("coverage", [])):
        errors.append("Choose an available stress–strain coverage category.")
    if any(value not in RESULT_TITLES for value in query.get("result", [])):
        errors.append("Choose an available result type.")
    if any(value not in NOTE_DETAILS for value in query.get("note", [])):
        errors.append("Choose an available data note.")
    if any(value not in PAIR_TITLES for key in ("pair", "unequal") for value in query.get(key, [])):
        errors.append("Choose a supported stress and total strain component.")
    if any(value not in GAP_TITLES for value in query.get("gap", [])):
        errors.append("Choose an available reason for a missing match.")
    if any(loading_condition(value) is None for value in query.get("loading_pair", [])):
        errors.append("Choose a complete loading type and mode.")
    if query.get("measure") and query["measure"] not in MEASURES:
        errors.append("Choose temperature, grain number or discretization count.")
    if query.get("group") and query["group"] not in CATEGORY_TITLES:
        errors.append("Choose an available category.")
    if query.get("material_group") and query["material_group"] not in MATERIAL_GROUPS:
        errors.append("Choose phase or texture for materials and microstructure.")
    if query.get("component") and query["component"] not in {"equivalent", "11", "22", "33", "12", "13", "23"}:
        errors.append("Choose an available response component.")
    if query.get("curve") and (len(query["curve"]) > 20 or not query["curve"].isascii()
                              or not query["curve"].isdigit() or int(query["curve"]) < 1):
        errors.append("Choose a data object from this selection.")
    ranges = query.get("range", [])
    if any(key in query for key in ("lo", "hi", "inclusive")):
        ranges.append(":".join([query.get("measure", ""), query.pop("lo", ""),
                               query.pop("hi", ""), query.pop("inclusive", "1")]))
    intervals = []
    for index, value in enumerate(ranges):
        parts = value.split(":")
        if len(parts) != 4:
            errors.append("Choose a valid numeric interval from a distribution.")
            continue
        measure, low, high, inclusive = parts
        low, high = number(low, boundary=True), number(high, boundary=True)
        if (measure not in MEASURES or low is None or high is None
                or low < 0 or high < low or inclusive not in {"0", "1"}):
            errors.append("Choose a valid numeric interval from a distribution.")
        else:
            intervals.append((index, measure, low, high, inclusive == "1"))
    if ranges:
        query["range"] = ranges
    return query, list(dict.fromkeys(errors)), intervals


def compile_filters(query, intervals):
    """Normalize each bookmarked condition once before checking the live scope"""
    categories = {}
    for key in CATEGORY_TITLES:
        if not query.get(key):
            continue
        normalize = {"software": software_name, "phase": phase_name}.get(key, str)
        categories[key] = {normalize(value).casefold() for value in query[key]}
    fields = {"result": "results", "note": "notes", "pair": "curve_components", "unequal": "unequal_pairs"}
    flags = [(field, set(query[key])) for key, field in fields.items() if query.get(key)]
    gaps = query.get("gap", ())
    loading = {tuple(label.casefold() for label in loading_condition(value))
               for value in query.get("loading_pair", ())}
    coverage = [key == "matching" for key in query.get("coverage", ())]

    def matches(record):
        for key, labels in categories.items():
            if not labels.issubset({value.casefold() for value in record["categories"][key]}):
                return False
        for field, selected in flags:
            if not selected.issubset(record[field]):
                return False
        if gaps and any(reason != record["gap"] for reason in gaps):
            return False
        if loading and not loading.issubset({(kind.casefold(), mode.casefold())
                                             for kind, mode in record["loading_pairs"]}):
            return False
        if coverage and any(bool(record["curve_components"]) != value for value in coverage):
            return False
        for _index, measure, low, high, inclusive in intervals:
            if not any(in_bin(value, low, high, inclusive) for value in record["numeric"][measure]):
                return False
        return True

    return matches


@never_cache
@login_required
def index(request):
    """
    Display trustworthy statistics and matching objects under the same permissions

    Parameters
    ----------
    request : HttpRequest
        Authenticated request with a data scope or a selection in the legacy object list.

    Returns
    -------
    HttpResponse
        Rendered statistical workspace with ordinary GET navigation.
    """
    if request.GET.get("show") != "objects" and any(key in request.GET for key in (*FILTER_KEYS, *VIEW_KEYS)):
        scope_query = {key: request.GET.getlist(key) for key in ("scope", "include_private") if key in request.GET}
        return redirect(chart_url(scope_query))
    query, errors, intervals = parse_filters(request.GET)
    if not errors and query.get("scope") in LEGACY_SCOPES:
        return redirect(chart_url(query, {"scope": "public", "include_private": None}))
    group = query.get("group") or "software"
    if group in MATERIAL_GROUPS:
        query.setdefault("material_group", group)
        group = query["group"] = "software"
    material_group = query.get("material_group") or "phase"
    scope = query.get("scope", "public")
    scope_valid = (
        scope in SCOPES and len(request.GET.getlist("scope")) <= 1
        and query.get("include_private", "0") in {"0", "1"}
        and len(request.GET.getlist("include_private")) <= 1
    )
    include_private = scope_valid and scope == "mine" and query.get("include_private") == "1"
    if scope == "public" and not errors:
        query.pop("include_private", None)
    objects = JSONData.objects.all()
    if scope == "mine":
        objects = objects.filter(owner=request.user)
        if not include_private:
            objects = objects.filter(access_type="all")
    else:
        objects = objects.filter(access_type="all")
    show_objects = query.get("show") == "objects"
    conditions = any(query.get(key) for key in MULTIPLE_FILTERS)
    list_only = show_objects and not any(key in request.GET for key in (*FILTER_KEYS, *VIEW_KEYS))
    selection = ChartSelection(
        objects.none() if errors else objects,
        compile_filters(query, intervals) if conditions and not errors else None,
        list_only=list_only,
    )
    base_count = objects.count() if errors and scope_valid else selection.base_count
    total = selection.total
    retained_query = dict(query)
    single_keys = {"scope", "include_private", *VIEW_KEYS, *FILTER_KEYS} - set(MULTIPLE_FILTERS)
    for key in single_keys:
        values = request.GET.getlist(key)
        if len(values) > 1:
            retained_query[key] = [value.strip() for value in values]
    active_filters = []
    titles = {**CATEGORY_TITLES, "result": "Results", "note": "Data note", "coverage": "Coverage",
              "pair": "Matched component", "unequal": "Different lengths", "gap": "No match",
              "loading_pair": "Loading type and mode"}
    for key, title in titles.items():
        for index, selected in enumerate(query.get(key, [])):
            value = selected
            if key == "result":
                value = RESULT_TITLES.get(value, value)
            if key == "note":
                value = NOTE_DETAILS.get(value, (value, ""))[0]
            if key == "coverage":
                value = COVERAGE_TITLES.get(value, value)
            if key in {"pair", "unequal"}:
                value = PAIR_TITLES.get(value, value)
            if key == "gap":
                value = GAP_TITLES.get(value, value)
            if key == "loading_pair" and (pair := loading_condition(value)):
                value = " / ".join(pair)
            remaining = query[key][:index] + query[key][index + 1:]
            active_filters.append({"label": f"{title}: {value}", "url": chart_url(retained_query, {key: remaining})})
    for index, measure, low, high, inclusive in intervals:
        title, unit, _observation = MEASURES[measure]
        value = interval_label(measure, low, high, inclusive)
        exact = str(low) if low == high and inclusive else f"{low} to {'<' if not inclusive else ''}{high}"
        active_filters.append({"label": f"{title}: {value} {unit}".strip(),
                               "description": f"{title}: {exact} {unit}".strip(),
                               "url": chart_url(retained_query, {"range": query["range"][:index] + query["range"][index + 1:]})})
    for index, value in enumerate(query.get("range", [])):
        if index not in {interval[0] for interval in intervals}:
            active_filters.append({"label": f"Interval: {value}",
                                   "url": chart_url(retained_query, {"range": query["range"][:index] + query["range"][index + 1:]})})
    page = selection.page(query.get("page"))
    clear_params = {"scope": scope if scope in SCOPES else "public"}
    if include_private:
        clear_params["include_private"] = "1"
    for key, choices in (("material_group", MATERIAL_GROUPS), ("group", SETUP_GROUPS), ("measure", MEASURES)):
        if query.get(key) in choices:
            clear_params[key] = query[key]
    clear_url = chart_url(clear_params)
    context = {
        "segment": "charts", "scope": scope, "scope_label": SCOPES.get(scope, "Public database"),
        "include_private": include_private, "scope_valid": scope_valid,
        "scope_options": SCOPES.items(), "base_count": base_count, "total_objects": total,
        "active_filters": active_filters, "filter_errors": errors, "clear_url": clear_url,
        "objects_page": page,
        "records_url": chart_url(retained_query, objects=True),
        "overview_url": chart_url(retained_query, {key: None for key in (*FILTER_KEYS, *VIEW_KEYS, "show")}),
        "previous_url": chart_url(query, {"page": page.previous_page_number()}, objects=True) if page.has_previous() else "",
        "next_url": chart_url(query, {"page": page.next_page_number()}, objects=True) if page.has_next() else "",
    }
    if not list_only:
        context.update(statistics_context(selection.stats, query, group, material_group, request.GET))
        if not show_objects and total:
            context["chart_figures"] = chart_figures(context)
        if show_objects and active_filters and total > 1:
            context["refinements"] = refinements(context)
            context["open_refinements"] = any(row["page"] and row["page"]["active"]
                                              for row in context["refinements"])
    template = "charts/records.html" if show_objects else "charts/index.html"
    return render(request, template, context)


def refinements(context):
    """Offer only conditions that narrow the current result set, with distinct object counts"""
    groups = []
    total = context["total_objects"]

    def add(key, title, rows, page=None):
        options = []
        for row in rows:
            count = row.get("object_count", row["count"])
            if 0 < count < total:
                options.append({"label": row.get("visible_label", row["label"]), "count": count,
                                "url": row.get("records_url") or row["url"]})
        if options or (page and (page["previous"] or page["next"])):
            groups.append({"key": key, "title": title, "options": options, "page": page})

    add("pair", "Matching component", context["pair_rows"])
    add("coverage", "Coverage", context["coverage_rows"])
    add("outputs", "Individual outputs", context["output_rows"])
    add("equivalent", "Equivalent pairs", context["equivalent_rows"])
    add("unequal", "Different lengths", [{"label": row["label"], "count": row["unequal"],
                                         "url": row["unequal_url"]} for row in context["pair_rows"]])
    add("gap", "Why objects have no match", context["gap_rows"])
    for category in (context["phase_category"], *context["setup_groups"]):
        page = category["finder"]
        add(category["key"], category["title"], page["rows"], page)
    page = context["loading_matrix"]["finder"]
    add("loading", "Loading type and mode", page["rows"], page)
    for item in context["distributions"]:
        unit = f' ({item["unit"]})' if item["unit"] else ""
        options = [*item["frequent"], *item["bins"]]
        if item["key"] != "temperature":
            # A discrete bin that contains just one integer can repeat an exact setting.
            options = {row["visible_label"]: row for row in reversed(options)}
            options = sorted(options.values(), key=lambda row: number(row["low"], boundary=True))
        add(item["key"], item["title"] + unit, options)
    add("note", "Data notes", context["note_rows"])
    return groups


def label_page(rows, key, query, params, *, expanded=False):
    """Keep long lists out of the initial page while preserving complete category counts"""
    panel = ("more-" if expanded else "find-") + key
    active = params.get("panel") == panel
    page = Paginator(rows, LABEL_PAGE_SIZE).get_page(params.get("part") if active else 1)

    def link(number):
        return chart_url(query, {"panel": panel, "part": number}) + "#" + panel

    return {
        "id": panel, "rows": page.object_list, "total": len(rows), "active": active,
        "start": page.start_index(), "end": page.end_index(),
        "previous": link(page.previous_page_number()) if page.has_previous() else "",
        "next": link(page.next_page_number()) if page.has_next() else "",
    }


def expanded_plot(category, rows, query, params):
    """Wrap labels only for the slice that the user can see"""
    if not rows:
        return
    more = label_page(rows, category["key"], query, params, expanded=True)
    category["more"] = more
    category["more_plot"] = bar_plot(more["rows"], limit=LABEL_PAGE_SIZE, wrap_labels=True)


def statistics_context(stats, query, group, material_group, params):
    """Build the charts from groups of runs with identical statistical facts"""
    total = stats.total
    coverage_rows = []
    for key, label in COVERAGE_TITLES.items():
        matched = stats.results["matching_response"]
        count = matched if key == "matching" else total - matched
        coverage_rows.append({"key": key, "label": label, "count": count,
                              "percent_label": share_label(count, total),
                              "color": "#14766d" if key == "matching" else "#d9e3ee",
                              "percent": round(count * 100 / total, 1) if total else 0,
                              "records_url": refine_url(query, "coverage", key, objects=True),
                              "url": refine_url(query, "coverage", key)})
    categories = {}
    for key in CATEGORY_TITLES:
        category = stats.categories[key].rows(key, total)
        category["finder"] = label_page(category["rows"], key, query, params)
        for row in category["finder"]["rows"]:
            row["url"] = refine_url(query, key, row["label"])
            row["records_url"] = refine_url(query, key, row["label"], objects=True)
        categories[key] = category
    model_rows = []
    visible_models = []
    additional_models = []
    for key, family, color in (("elastic_model", "Elastic", "#7968aa"),
                               ("plastic_model", "Plastic", "#31877c")):
        family_rows = []
        for row in categories[key]["rows"]:
            family_rows.append({**row, "label": f'{row["label"]} ({family})',
                                "display_label": row["label"], "family": family, "color": color})
        model_rows.extend(family_rows)
        visible_models.extend(family_rows[:3])
        additional_models.extend(family_rows[3:])
    model_category = {
        "key": "models", "title": "Constitutive models", "rows": model_rows,
        "available": stats.with_models,
    }
    expanded_plot(model_category, additional_models, query, params)
    loading = stats.loading_matrix()
    loading.update(key="loading", title="Loading types & modes",
                   finder=label_page(loading["pairs"], "loading", query, params))
    for category in (categories["phase"], categories["texture"], categories["software"]):
        expanded_plot(category, category["rows"][6:], query, params)
    loading_plot = heatmap_plot(loading)
    shown_pairs = {(cell["type"].casefold(), cell["mode"].casefold()) for cell in loading_plot["cells"]}
    remaining = [{**row, "label": f'{row["type"]} / {row["mode"]}'} for row in loading["pairs"]
                 if (row["type"].casefold(), row["mode"].casefold()) not in shown_pairs]
    expanded_plot(loading, remaining, query, params)
    distributions = []
    for measure in MEASURES:
        item = distribution(stats, measure)
        for bucket in [*item["bins"], *item["frequent"]]:
            bounds = ":".join([measure, bucket["low"], bucket["high"], "1" if bucket["inclusive"] else "0"])
            bucket["url"] = refine_url(query, "range", bounds, measure=measure)
            bucket["records_url"] = refine_url(query, "range", bounds, objects=True)
        item["plot"] = histogram_plot(item)
        if measure == "grain_count" and item.get("box"):
            box = item["box"]
            bounds = ":".join([measure, box["low"], box["high"], "1"])
            box["url"] = refine_url(query, "range", bounds, measure=measure)
            item["box_plot"] = box_plot(item)
        distributions.append(item)
    result_rows = []
    for key, title in RESULT_TITLES.items():
        if key == "paired":
            continue
        count = stats.results[key]
        result_rows.append({"key": key, "title": title, "label": title, "count": count,
                            "percent": round(count * 100 / total, 1) if total else 0,
                            "records_url": refine_url(query, "result", key, objects=True),
                            "url": refine_url(query, "result", key)})
    note_rows = []
    for key, (title, description) in NOTE_DETAILS.items():
        count = stats.notes[key]
        if count:
            note_rows.append({"key": key, "title": title, "label": title, "description": description, "count": count,
                              "records_url": refine_url(query, "note", key, objects=True),
                              "url": refine_url(query, "note", key)})
    for row in categories["phase"]["finder"]["rows"]:
        phase = {"phase": [row["label"]]}
        row["all_url"] = row["records_url"]
        row["matched_url"] = chart_url(query, {**phase, "coverage": ["matching"]}, objects=True)
        row["unmatched_url"] = chart_url(query, {**phase, "coverage": ["without_matching"]}, objects=True)
    for row in loading["finder"]["rows"]:
        pair = json.dumps([row["type"], row["mode"]], ensure_ascii=False, separators=(",", ":"))
        row["label"] = f'{row["type"]} / {row["mode"]}'
        row["url"] = refine_url(query, "loading_pair", pair, objects=True)
    pair_rows = []
    for key, label in PAIR_TITLES.items():
        count = stats.components[key]
        unequal = stats.unequal[key]
        pair_rows.append({"key": key, "label": label, "count": count, "unequal": unequal,
                          "unequal_url": refine_url(query, "unequal", key, objects=True),
                          "url": refine_url(query, "pair", key, objects=True)})
    gap_rows = []
    for key, label in GAP_TITLES.items():
        count = stats.gaps[key]
        if count:
            gap_rows.append({"key": key, "label": label, "count": count,
                             "url": refine_url(query, "gap", key, objects=True)})
    selected_category = categories.get(group, categories["software"])
    material_category = categories.get(material_group, categories["phase"])
    measure = query.get("measure") or "temperature"
    selected_distribution = next((item for item in distributions if item["key"] == measure), distributions[0])
    controls = {"scope": [(key, query[key]) for key, choices in
                          (("material_group", MATERIAL_GROUPS), ("group", SETUP_GROUPS), ("measure", MEASURES))
                          if query.get(key) in choices]}
    output_rows = [row for row in result_rows if row["key"] in {"stress", "total_strain", "plastic_strain"}]
    setup_groups = [categories[key] for key in ("software", "texture", "elastic_model", "plastic_model")]
    finder_tab = "components"
    if categories["phase"]["finder"]["active"]:
        finder_tab = "phases"
    elif any(category["finder"]["active"] for category in (*setup_groups, loading)):
        finder_tab = "setup"
    return {
        "phase_count": len(categories["phase"]["rows"]),
        "texture_count": len(categories["texture"]["rows"]),
        "software_count": len(categories["software"]["rows"]),
        "matching_count": coverage_rows[0]["count"],
        "plastic_count": stats.results["plastic_strain"],
        "matching_url": refine_url(query, "result", "matching_response"),
        "plastic_url": refine_url(query, "result", "plastic_strain"),
        "categories": categories, "distributions": distributions,
        "coverage_rows": coverage_rows, "coverage_plot": pie_plot(coverage_rows, inner_radius=64),
        "coverage_percent": coverage_rows[0]["percent"],
        "coverage_label": coverage_rows[0]["percent_label"],
        "active_measure": query.get("measure", "temperature"), "result_rows": result_rows,
        "output_rows": output_rows, "output_plot": bar_plot(output_rows),
        "extra_output_rows": [row for row in result_rows if row["key"] in {"supplied_equivalent", "calculated_equivalent"}],
        "pair_rows": pair_rows, "gap_rows": gap_rows,
        "has_unequal_pairs": any(row["unequal"] for row in pair_rows),
        "setup_groups": setup_groups, "finder_tab": finder_tab,
        "equivalent_count": pair_rows[-1]["count"],
        "equivalent_rows": [dict(row, url=row["records_url"]) for row in result_rows
                            if row["key"] in ("supplied_pair", "derived_pair")],
        "note_rows": note_rows, "noted_objects": stats.noted,
        "material_options": [(key, CATEGORY_TITLES[key]) for key in MATERIAL_GROUPS],
        "material_group": material_group, "material_category": material_category,
        "material_plot": bar_plot(material_category["rows"]),
        "group_options": [(key, CATEGORY_TITLES[key]) for key in SETUP_GROUPS],
        "selected_category": selected_category,
        "category_plot": bar_plot(selected_category["rows"]), "group": group,
        "selected_distribution": selected_distribution, "histogram": histogram_plot(selected_distribution),
        "phase_category": categories["phase"], "phase_plot": bar_plot(categories["phase"]["rows"], wrap_labels=True),
        "software_category": categories["software"], "software_plot": column_plot(categories["software"]["rows"]),
        "texture_category": categories["texture"], "texture_plot": bubble_plot(categories["texture"]["rows"]),
        "model_category": model_category, "model_plot": bar_plot(visible_models, wrap_labels=True),
        "loading_matrix": loading, "loading_plot": loading_plot,
        "primary_distributions": distributions[:2],
        "control_params": controls,
    }
