"""Explore one explicit metadata match across the viewer's accessible data"""

import re
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Min
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .collection_navigation import navigation_fields, read_navigation, with_graph_context
from .graph_access import SCOPES, includes_record, read_scope, record_access, scoped_objects, scope_options
from .graph_facets import INDEX_VERSION, RULES
from .models import GraphFacet
from .research_collections import accessible_objects


MAX_DRAWN = 5
MAX_PICKS = 3
INVALID = "This graph selection is unavailable. Open the source object and choose a recorded field again."
PENDING = "The graph index is incomplete for this scope. Ask an administrator to finish indexing before comparing records."


def add_discovery_links(graph, obj, context, viewer):
    """Offer the same recorded conditions on the detail tab and in Graph"""
    graph["nodes"][0]["access"] = record_access(obj, viewer)
    graph["discovery_scope"] = SCOPES.get(
        context["graph_scope"], "This workspace" if context["graph_context"] else SCOPES["all"],
    )
    if obj.graph_index_version != INDEX_VERSION:
        graph["index_pending"] = True
        return
    base = reverse("graph_related", args=[obj.pk])
    by_id = {node["id"]: node for node in graph["nodes"]}
    shortcuts = {}
    facets = obj.graph_facets.filter(record__graph_index_version=INDEX_VERSION).order_by("pk")
    for facet in facets:
        node = by_id.get(facet.node)
        if node is None or facet.kind not in RULES:
            continue
        params = {"node": facet.node, "rule": facet.kind}
        if context["graph_scope"]:
            params["scope"] = context["graph_scope"]
        if context.get("detail_tab") == "graph":
            params["from"] = "detail"
        if graph["view"] == "detailed":
            params["view"] = "detailed"
        link = {
            "label": RULES[facet.kind][0], "value": _label(facet),
            "url": with_graph_context(base + "?" + urlencode(params), context["graph_context"]),
        }
        node.setdefault("discover", []).append(link)
        if facet.kind not in ("version", "orcid"):
            shortcuts.setdefault(facet.kind, link)
    graph["nodes"][0]["discover"] = list(shortcuts.values())


def _label(facet):
    return " · ".join(str(item["value"]).strip() for item in facet.evidence)


def _number(value):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", value) or int(value) > 9223372036854775807:
        raise ValueError(INVALID)
    return int(value)


def _arguments(params, navigation):
    names = {"node", "rule", "view", "from", "page", "scope", "focus", "pick", "graph_context"}
    if set(params) - names or any(len(params.getlist(k)) != 1 for k in params if k != "pick"):
        raise ValueError(INVALID)
    scope = read_scope(params, workspace=bool(navigation))
    if (params.get("rule") not in RULES or not re.fullmatch(r"relationship-[a-z0-9_-]{1,80}", params.get("node", ""))
            or params.get("view", "compact") not in {"compact", "detailed"}
            or params.get("from", "graph") not in {"graph", "detail"}):
        raise ValueError(INVALID)
    picks = [_number(value) for value in params.getlist("pick")]
    if len(picks) > MAX_PICKS or len(set(picks)) != len(picks):
        raise ValueError(INVALID)
    focus = _number(params["focus"]) if "focus" in params else None
    page = _number(params.get("page", "1"))
    return scope, picks, focus, page


def _object(facet, params, token, viewer, scope):
    summary = facet.record.collection_summary or {}
    pk = facet.record_id
    detail = reverse("json_data_detail", args=[pk])
    base = detail + "?tab=graph" if params.get("from") == "detail" else reverse("graph") + f"?object={pk}"
    if params.get("view") == "detailed":
        base += "&view=detailed"
    # A private reference can be compared to public matches. Its own graph must
    # remain reachable even when it falls outside the chosen candidate scope.
    if scope != "workspace" and (scope != "all" or token) and includes_record(facet.record, viewer, scope):
        base += "&scope=" + scope
        detail += "?scope=" + scope
    return {
        "pk": pk, "title": summary.get("title") or f"Data object {pk}",
        "access": record_access(facet.record, viewer),
        "identifier": summary.get("identifier") or f"Object {pk}", "evidence": facet.evidence,
        "graph_url": with_graph_context(base, token) + f"#{facet.node}-info",
        "detail_url": with_graph_context(detail, token),
    }


def _differences(source, target):
    """Compare summary text only, leaving absent values and interpretation to Study"""
    left, right = source.record.collection_summary or {}, target.record.collection_summary or {}
    for key, label in (("loading", "Loading"), ("software_version", "Version"), ("software", "Software"),
                       ("phase", "Phase"), ("creator", "Creator"), ("relations", "Reference")):
        a, b = left.get(key), right.get(key)
        if a and b and a.strip() != b.strip():
            yield {"label": label, "left": a, "right": b}


def _context(request, source, candidates, scope, picks, focus, number, navigation):
    # Many entries of the same object can match. Show its first recorded occurrence once.
    matched = GraphFacet.objects.filter(
        kind=source.kind, digest=source.digest, record__in=candidates,
        record__graph_index_version=INDEX_VERSION,
    )
    first = matched.values("record_id").annotate(first=Min("pk")).values("first")
    # The subquery already enforces access, scope and index version. Repeating it on
    # the outer rows makes SQLite probe every accessible ID for each matching ID.
    results = GraphFacet.objects.filter(pk__in=first).select_related("record").only(
        "node", "evidence", "record__id", "record__collection_summary", "record__owner_id", "record__access_type",
    ).order_by("-record__uploaded_at", "-record_id")
    page = Paginator(results, 25).get_page(number)
    current = list(page)
    loaded = {facet.record_id: facet for facet in current}
    pinned = set(picks)
    if focus:
        pinned.add(focus)
    missing = pinned - loaded.keys()
    if missing:
        loaded.update((facet.record_id, facet) for facet in results.filter(record_id__in=missing))
    if not pinned <= loaded.keys():
        raise ValueError(INVALID)
    params = request.GET
    fields = navigation_fields(navigation)
    token = fields["graph_context"]
    base = {key: params[key] for key in ("node", "rule", "from", "view", "graph_context") if key in params}

    def url(*, selected=picks, inspect=None, on_page=page.number, within=scope):
        state = {**base, "scope": within, "pick": selected}
        if on_page > 1:
            state["page"] = on_page
        if inspect:
            state["focus"] = inspect
        return request.path + "?" + urlencode(state, doseq=True)

    def scope_url(key):
        return url(selected=[], on_page=1, within=key)

    workspace_label = ""
    if navigation:
        workspace_label = "This collection" if navigation.get("collection") else "This selection"
    source_row = _object(source, params, token, request.user, scope)
    by_id = {}
    for pk, facet in loaded.items():
        row = _object(facet, params, token, request.user, scope)
        row.update(selected=pk in picks, inspect_url=url(inspect=pk))
        if pk in picks:
            row["toggle_url"] = url(selected=[item for item in picks if item != pk], inspect=pk)
        elif len(picks) < MAX_PICKS:
            row["toggle_url"] = url(selected=[*picks, pk], inspect=pk)
        by_id[pk] = row
    rows = [by_id[facet.record_id] for facet in current]
    active = focus or (rows[0]["pk"] if rows else None)
    # Keep visible neighbours in their original positions when inspecting another card.
    visible = list(by_id)[:MAX_DRAWN]
    for pk in [*picks, active]:
        if pk and pk not in visible:
            slot = max(index for index, key in enumerate(visible) if key not in pinned)
            visible[slot] = pk
    drawn = [by_id[pk] for pk in visible]
    total = page.paginator.count
    extra = total - len(drawn)
    slots = len(drawn) + bool(extra)
    for index, row in enumerate(drawn):
        row["y"] = 2 * index + 1
    return {
        **fields, "source": source_row, "rule": RULES[source.kind][0], "rule_text": RULES[source.kind][1],
        "match_label": _label(source), "scope": scope, "match_count": total, "rows": rows, "page": page,
        "drawn": drawn, "extra": extra, "slots": slots, "span": slots * 2,
        "inspected": by_id.get(active), "chosen": [source_row, *(by_id[pk] for pk in picks)],
        "differences": list(_differences(source, loaded[active])) if active else [],
        "next_url": url(on_page=page.next_page_number()) if page.has_next() else "",
        "previous_url": url(on_page=page.previous_page_number()) if page.has_previous() else "",
        "scope_options": scope_options(scope, scope_url, workspace_label=workspace_label),
        "all_url": scope_url("all"),
    }


@login_required
@require_GET
@never_cache
def graph_related(request, pk):
    """Resolve the matching value on the server and apply access before counting or paging"""
    template = "pages/graph_related.html"
    if pk > 9223372036854775807:
        raise Http404
    accessible = accessible_objects(request.user)
    obj = get_object_or_404(accessible.only("pk", "graph_index_version"), pk=pk)
    try:
        navigation = read_navigation(request)
        params = request.GET
        scope, picks, focus, page = _arguments(params, navigation)
        candidates = accessible.exclude(pk=pk)
        if scope == "workspace":
            if navigation["kind"] == "collection":
                candidates = candidates.filter(research_collections=navigation["collection"])
            else:
                candidates = candidates.filter(pk__in=navigation["ids"])
        else:
            candidates = scoped_objects(candidates, request.user, scope)
        if obj.graph_index_version != INDEX_VERSION or candidates.exclude(graph_index_version=INDEX_VERSION).exists():
            return render(request, template, {"error": PENDING}, status=503)
        source = GraphFacet.objects.filter(
            record_id=pk, node=params["node"], kind=params["rule"],
            record__in=accessible.filter(graph_index_version=INDEX_VERSION),
        ).select_related("record").defer("record__data", "record__hdf5_payload").first()
        if source is None:
            raise ValueError(INVALID)
        context = _context(request, source, candidates, scope, picks, focus, page, navigation)
    except ValueError:
        return render(request, template, {"error": INVALID}, status=400)
    return render(request, template, context)
