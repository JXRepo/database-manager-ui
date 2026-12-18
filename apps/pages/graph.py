"""
Open one accessible data object in the Graph workspace
"""

from itertools import batched
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models.fields.json import KT
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.dyn_api.metadata_compat import field_value, metadata_view

from .advanced_search import whole_word_matcher
from .collection_navigation import navigation_context, object_graph_links, with_graph_context
from .detail_relationships import build_relationship_graph
from .collection_predicates import COLLECTION_PREDICATES
from .graph_access import includes_record, read_scope, record_access, scoped_objects, scope_options
from .graph_vocabulary import ATTRIBUTES, DCMI, NODE_TYPES, RELATIONS
from .graph_related import add_discovery_links
from .research_collections import accessible_objects
from .views import _assistant_text, _build_mechanical_bc_items, _graph_plot_variables


def _object_option(obj, viewer):
    """
    Read a selector label without normalizing or retaining the object's arrays

    Parameters
    ----------
    obj : JSONData
        An accessible record fetched for the current selector page.
    viewer : User
        Signed in user viewing this object.

    Returns
    -------
    dict
        Local record ID, title and supplied identifier.
    """
    return {
        "pk": obj.pk, "access": record_access(obj, viewer),
        "title": _assistant_text(field_value(obj.data, "title")),
        "identifier": _assistant_text(field_value(obj.data, "identifier")),
    }


def _object_choices(objects, query, page_number, viewer):
    """
    Prepare one bounded selector page using the existing whole word matcher

    Search indexed titles and identifiers, with a fallback for legacy records.
    Without a query, pagination happens in the database before reading labels.

    Parameters
    ----------
    objects : QuerySet
        Records already restricted to the viewer's access.
    query : str
        Optional title or identifier words.
    page_number : str or None
        Requested selector page.
    viewer : User
        Signed in user viewing this page.

    Returns
    -------
    tuple
        Page metadata and its list of object summaries.
    """
    labels = objects.annotate(
        picker_title=KT("collection_summary__title"), picker_identifier=KT("collection_summary__identifier"),
    ).only("pk", "owner_id", "access_type").order_by("-uploaded_at", "-pk")

    def options(rows):
        for obj in rows.iterator(chunk_size=100):
            if obj.picker_title is not None:
                yield {"pk": obj.pk, "title": obj.picker_title, "identifier": obj.picker_identifier or "",
                       "access": record_access(obj, viewer)}
            else:
                legacy = objects.only("pk", "data", "owner_id", "access_type").filter(pk=obj.pk).first()
                if legacy is not None:
                    yield _object_option(legacy, viewer)

    page_size = 25
    if query:
        matches = whole_word_matcher(query.split())
        filtered = (item for item in options(labels) if matches((item["title"], item["identifier"])))
        # Match Paginator's fallback to the first or last page without keeping every label.
        try:
            requested = int(page_number)
        except (TypeError, ValueError):
            requested = 1
        count = 0
        selected = last = ()
        for number, last in enumerate(batched(filtered, page_size), 1):
            count += len(last)
            if number == requested:
                selected = last
        page = Paginator(range(count), page_size).get_page(page_number)
        page.object_list = list(selected or last)
        return page, page.object_list
    page = Paginator(labels, page_size).get_page(page_number)
    return page, list(options(page.object_list))


@login_required
@require_GET
@never_cache
def graph_view(request):
    """
    Show a selected record's graph and an optional accessible object picker

    The workspace and selector apply the same owner, public and explicit share
    rules as detail pages. Invalid selections never fall back to another record.

    Parameters
    ----------
    request : HttpRequest
        A GET request with optional object, view, choose, scope, q and page arguments.

    Returns
    -------
    HttpResponse
        Graph workspace, object chooser or a clear invalid selection response.
    """
    if not any(key in request.GET for key in ("object", "choose", "scope", "q", "page")):
        from .research_collections import _index_response

        return _index_response(request, graph_home=True)
    values = request.GET.getlist("object")
    value = values[0] if values else ""
    invalid = len(values) > 1 or bool(value and (
        not value.isascii() or not value.isdecimal() or len(value) > 19
    ))
    if not invalid and value:
        invalid = not 0 < int(value) <= 9223372036854775807
    if invalid:
        return render(request, "pages/graph.html", {
            "selection_error": "Choose one valid data object to open its graph.",
        }, status=400)

    try:
        scope = read_scope(request.GET)
    except ValueError as exc:
        return render(request, "pages/graph.html", {"selection_error": str(exc)}, status=400)
    accessible = scoped_objects(accessible_objects(request.user), request.user, scope)
    obj = get_object_or_404(accessible, pk=int(value)) if value else None
    view = "detailed" if request.GET.getlist("view") == ["detailed"] else "compact"
    graph = None
    current = None
    if obj is not None:
        metadata = metadata_view(obj.data)
        graph = build_relationship_graph(
            metadata, _graph_plot_variables(metadata), view=view, original=obj.data,
        )
        has_loading = any(node["kind"] == "loading" for node in graph["nodes"])
        graph["has_loading_details"] = has_loading and any(
            item["is_defined"] for item in _build_mechanical_bc_items(metadata)
        )
        current = _object_option(obj, request.user)

    choose = obj is None or request.GET.get("choose") == "1"
    query = request.GET.get("q", "").strip()
    context = {
        "data_object": obj, "current_object": current, "relationship_graph": graph,
        "choose_object": choose, "object_query": query, "object_options": [],
        "graph_view_mode": view, "scope": scope,
    }
    context.update(navigation_context(request))
    # Omit the default unless it overrides a collection or selection.
    scope_params = {"scope": scope} if scope != "all" or ("scope" in request.GET and context["graph_context"]) else {}
    context["graph_scope"] = scope_params.get("scope", "")
    if obj is not None:
        context.update(object_graph_links(obj.pk, view, context["graph_context"], context["graph_scope"]))
        add_discovery_links(graph, obj, context, request.user)
        params = request.GET.copy()
        params["object"] = obj.pk
        for mode in ("compact", "detailed"):
            params["view"] = mode
            context[f"graph_{mode}_url"] = with_graph_context(
                reverse("graph") + "?" + params.urlencode(), context["graph_context"],
            )
    if choose:
        page, options = _object_choices(accessible, query, request.GET.get("page"), request.user)
        params = {"choose": "1", **scope_params}
        if view == "detailed":
            params["view"] = view
        if obj is not None:
            params["object"] = obj.pk
        if context["graph_context"]:
            params["graph_context"] = context["graph_context"]
        context["clear_url"] = reverse("graph") + "?" + urlencode(params)
        if query:
            params["q"] = query

        def scope_url(key):
            target = {**params, "scope": key}
            if obj is not None and not includes_record(obj, request.user, key):
                target.pop("object")
            return reverse("graph") + "?" + urlencode(target)

        context["scope_options"] = scope_options(scope, scope_url)
        for option in options:
            option_params = {"object": option["pk"], **scope_params}
            if view == "detailed":
                option_params["view"] = view
            option["graph_url"] = with_graph_context(
                reverse("graph") + "?" + urlencode(option_params),
                context["graph_context"],
            )
        context.update(object_options=options, option_page=page)
        if page.has_previous():
            context["previous_objects_url"] = reverse("graph") + "?" + urlencode(
                {**params, "page": page.previous_page_number()},
            )
        if page.has_next():
            context["next_objects_url"] = reverse("graph") + "?" + urlencode(
                {**params, "page": page.next_page_number()},
            )
    return render(request, "pages/graph.html", context)


@require_GET
def graph_vocabulary(request):
    """Show the definitions used by object graphs and collection assertions"""
    if request.GET.get("format") == "jsonld":
        namespace = request.build_absolute_uri(reverse("graph_vocabulary")) + "#"
        terms = [
            {"@id": namespace + item.term, "@type": "rdfs:Class", "rdfs:label": item.label, "rdfs:comment": item.definition}
            for item in NODE_TYPES.values() if ":" not in item.term
        ]
        for key, relation in RELATIONS.items():
            if ":" in key:
                continue  # Standard terms keep the domain and range declared by their publisher.
            source = NODE_TYPES[relation.source].term
            target = NODE_TYPES[relation.target].term
            terms.append({
                "@id": namespace + key, "@type": "rdf:Property",
                "rdfs:label": relation.label, "rdfs:comment": relation.definition,
                "rdfs:domain": {"@id": source if ":" in source else namespace + source},
                "rdfs:range": {"@id": target if ":" in target else namespace + target},
            })
        terms.extend({"@id": namespace + key, "@type": "rdf:Property", "rdfs:comment": definition}
                     for key, definition in ATTRIBUTES.items())
        return JsonResponse({
            "@context": {"rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
                         "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
                         "dcmitype": "http://purl.org/dc/dcmitype/"},
            "@graph": terms,
        }, content_type="application/ld+json")
    relations = [
        {"term": term, "label": relation.label, "definition": relation.definition,
         "source": NODE_TYPES[relation.source].label, "target": NODE_TYPES[relation.target].label}
        for term, relation in RELATIONS.items()
    ]
    return render(request, "pages/graph_vocabulary.html", {
        "node_types": NODE_TYPES.values(), "relations": relations, "attributes": ATTRIBUTES,
        "collection_terms": COLLECTION_PREDICATES, "dcmi": DCMI,
    })
