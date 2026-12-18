import json
from collections import Counter
from itertools import batched

from django.db.models import Case, F, When

from apps.dyn_api.metadata_compat import metadata_view
from .advanced_search import basic_search_content, whole_word_matcher


LISTING_BATCH_SIZE = 200
PHASE_NAME_KEYS = ("phase_name", "name", "phase_identifier", "identifier")
FILTER_FIELDS = (
    ("access", "Access", ()),
    ("software", "Software", ("name", "software_name")),
    ("phase", "Phase", PHASE_NAME_KEYS),
    ("creator", "Creator", ("name", "creator_name", "author")),
)


def _metadata_names(value, name_keys):
    """
    Extract distinct text names from one metadata field

    Only explicit name keys contribute labels from dictionaries. Parameter
    values and numeric phase identifiers do not become dropdown choices.

    Parameters
    ----------
    value : object
        JSON field containing text, a list, or named objects.
    name_keys : tuple
        Recognized name keys in preferred order.

    Returns
    -------
    dict
        Names indexed by their trimmed, case insensitive values.
    """
    names = {}
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            label = item.strip()
            if label:
                names.setdefault(label.casefold(), label)
        elif isinstance(item, list):
            pending.extend(reversed(item))
        elif isinstance(item, dict):
            for key in name_keys:
                name = item.get(key)
                if isinstance(name, str) and name.strip():
                    pending.append(name)
                    break
                if isinstance(name, list) and name:
                    pending.append(name)
                    break
    return names


def listing_projection(data):
    """Keep short text labels for common filters, never simulation arrays or grants"""
    fields = ("identifier", "title", "creator", "creator_affiliation", "software", "keywords", "date")
    labels = {key: data[key] for key in fields if key in data}
    labels["phase"] = list(_metadata_names(data.get("phase"), PHASE_NAME_KEYS).values())
    remaining = 8192
    for value in labels.values():
        items = value if isinstance(value, list) else [value]
        for item in items:
            if not isinstance(item, str):
                return None
            remaining -= len(item) + 2
            if remaining < 0:
                return None
    limit = 8192
    if len(json.dumps(labels, ensure_ascii=False).encode("utf-8")) > limit:
        return None
    text = basic_search_content(data, limit=remaining)
    if text is not None:
        labels["search"] = text
        if len(json.dumps(labels, ensure_ascii=False).encode("utf-8")) > limit:
            del labels["search"]
    return labels


def _missing_sources(queryset, missing):
    """Stream only the required originals in label order under the same live access filter"""
    if not missing:
        return
    order = Case(*(When(pk=pk, then=index) for pk, index in missing.items()))
    sources = queryset.filter(pk__in=missing).only("owner_id", "access_type", "uploaded_at", "data")
    yield from sources.order_by(order).iterator(chunk_size=1)


def listing_records(queryset, *, require_text=False):
    """Batch compact labels even if a few records need original data for exact matches"""
    key = "search" if require_text else "phase"
    rows = queryset.defer("data", "collection_summary").annotate(list_fields=F("collection_summary__listing"))
    for batch in batched(rows.iterator(chunk_size=LISTING_BATCH_SIZE), LISTING_BATCH_SIZE):
        missing = {row.pk: i for i, row in enumerate(batch) if key not in (row.list_fields or {})}
        sources = _missing_sources(queryset, missing)
        source = next(sources, None)
        for obj in batch:
            if obj.pk in missing:
                if source is None or source.pk != obj.pk:
                    # Deleted or no longer accessible. Keep the next source for its own row.
                    continue
                obj = source
                obj.list_fields = metadata_view(obj.__dict__.pop("data"))
            elif require_text:
                obj.keyword_text = obj.list_fields["search"]
            yield obj
            del obj.list_fields
            obj.__dict__.pop("keyword_text", None)
            if obj is source:
                # Exhaust the final database cursor here, before the transaction can end.
                source = next(sources, None)


def filter_my_data_objects(data_objects, query, *, prepare, normalize, results):
    """
    Filter owned objects and build dropdown choices with matching counts

    The caller supplies only the current user's objects. Each option counts
    records satisfying the other selected filters, counting each object once.

    Parameters
    ----------
    data_objects : iterable
        Owned JSONData objects in display order.
    query : QueryDict
        Selected dropdown values from the GET request.
    prepare : callable
        Build the display row before releasing the current object's samples.
    normalize : callable
        Use the same title and identifier text as the common search filters.
    results : ObjectResults
        Count all matching objects and retain only the requested page.

    Returns
    -------
    dict
        Dropdown definitions and the unfiltered record count.
    """
    find = query.get("find", "").strip()
    matches_name = whole_word_matcher(find.split())
    selected = {}
    labels = {}
    counts = {}
    totals = Counter()
    for name, label, name_keys in FILTER_FIELDS:
        selected[name] = query.get(name, "").strip().casefold()
        labels[name] = {}
        counts[name] = Counter()
    labels["access"] = {"public": "Public", "private": "Private"}

    total_count = 0
    for obj in data_objects:
        total_count += 1
        data = obj.list_fields
        access = "public" if obj.access_type == "all" else "private"
        values = {"access": {access: labels["access"][access]}}
        for name, label, name_keys in FILTER_FIELDS[1:]:
            values[name] = _metadata_names(data.get(name), name_keys)

        mismatched = set()
        for name, names in values.items():
            for value, label in names.items():
                labels[name].setdefault(value, label)
            if selected[name] and selected[name] not in names:
                mismatched.add(name)

        if find and not matches_name(normalize(data.get(key)) for key in ("title", "identifier")):
            continue
        if not mismatched and results.includes_next_match():
            results.rows.append(prepare(obj, data=data))
        for name, names in values.items():
            if not mismatched or mismatched == {name}:
                totals[name] += 1
                counts[name].update(names.keys())

    filters = []
    for name, label, name_keys in FILTER_FIELDS:
        value = selected[name]
        if value and value not in labels[name]:
            labels[name][value] = query.get(name).strip()
        choices = labels[name].items()
        if name != "access":
            choices = sorted(choices)
        options = []
        for option_value, option_label in choices:
            options.append({
                "value": option_value,
                "label": option_label,
                "count": counts[name][option_value],
            })
        filters.append({
            "name": name, "label": label, "value": value,
            "options": options, "total": totals[name],
        })

    return {
        "my_data_filters": filters,
        "my_data_find": find,
        "total_count": total_count,
        "has_active_filters": bool(find) or any(selected.values()),
    }
