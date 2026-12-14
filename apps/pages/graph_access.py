"""Narrow already accessible graph records and describe their visibility to the viewer"""

from typing import NamedTuple


class Access(NamedTuple):
    key: str
    label: str
    hint: str
    color: str


PUBLIC = Access("public", "Public", "Visible to everyone signed in to the platform", "#117457")
PRIVATE = Access("private", "Private", "Only you and people you share it with can view this object.", "#924d0e")
SHARED = Access("shared", "Shared with me", "Private data shared with you by its owner", "#6646a1")
SCOPES = {
    "all": "All accessible data",
    "public": "Public only",
    "mine": "My data",
    "shared": "Shared with me",
}


def record_access(obj, viewer):
    """Describe an accessible record without persisting viewer information"""
    if obj.access_type == "all":
        return PUBLIC
    return PRIVATE if obj.owner_id == viewer.pk else SHARED


def read_scope(params, *, workspace=False):
    """Reject ambiguous scopes before browsing or counting records"""
    values = params.getlist("scope")
    if not values:
        return "workspace" if workspace else "all"
    if len(values) != 1 or not (values[0] in SCOPES or (workspace and values[0] == "workspace")):
        raise ValueError("Choose a valid data scope.")
    return values[0]


def scoped_objects(accessible, viewer, scope):
    """Filter the access checked queryset before search, counts or pagination"""
    if scope == "public":
        return accessible.filter(access_type="all")
    if scope == "mine":
        return accessible.filter(owner=viewer)
    if scope == "shared":
        return accessible.filter(shared_with_viewer=True).exclude(owner=viewer).exclude(access_type="all")
    if scope == "all":
        return accessible
    raise ValueError("Choose a valid data scope.")


def includes_record(obj, viewer, scope):
    """Keep the current graph only for scopes that include its record"""
    if scope == "mine":
        return obj.owner_id == viewer.pk
    return scope == "all" or record_access(obj, viewer).key == scope


def scope_options(scope, url_for, *, workspace_label=""):
    """Build ordinary navigation links so scope changes work without scripts"""
    labels = {"workspace": workspace_label, **SCOPES} if workspace_label else SCOPES
    return [
        {"key": key, "label": label, "current": key == scope, "url": url_for(key)}
        for key, label in labels.items()
    ]
