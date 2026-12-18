"""Bound the object rows retained for a single search or My Data page"""

from django.conf import settings
from django.core.paginator import Paginator
from django.shortcuts import redirect, render

from .research_collections import MAX_SELECTION_OBJECTS


DEFAULT_PAGE_SIZE = 100


class ObjectResults:
    """Count all matches while preparing summaries for only the current page"""

    def __init__(self, query):
        raw = query.get("page", "")
        self.number = int(raw) if raw.isascii() and raw.isdecimal() and len(raw) <= 9 else 1
        self.number = max(self.number, 1)
        bulk = query.get("per_page") == str(settings.MAX_BULK_OBJECTS)
        self.size = settings.MAX_BULK_OBJECTS if bulk else DEFAULT_PAGE_SIZE
        self.start = (self.number - 1) * self.size
        self.rows = []
        self.count = 0

    def includes_next_match(self):
        """Apply the window during a metadata scan"""
        self.count += 1
        return self.start < self.count <= self.start + self.size

    def database_page(self, queryset):
        """Limit access only results in SQL while retaining the permission filter"""
        self.count = queryset.count()
        if self.start >= self.count:
            return queryset.none()
        if self.count <= self.size:
            return queryset
        ids = queryset.values("pk")[self.start:self.start + self.size]
        return queryset.filter(pk__in=ids)

    def render(self, request, template, context):
        """Restore an available page after deletion, revocation or a stale bookmark"""
        page = Paginator(range(self.count), self.size).get_page(self.number)
        if page.number != self.number:
            query = request.GET.copy()
            query["page"] = page.number
            return redirect(f"{request.path}?{query.urlencode()}")
        context.update({
            "result_page": page,
            "data_objects": self.rows,
            "result_count": self.count,
            "default_page_size": DEFAULT_PAGE_SIZE,
            "bulk_page_size": settings.MAX_BULK_OBJECTS,
            "graph_selection_limit": MAX_SELECTION_OBJECTS,
        })
        return render(request, template, context)
