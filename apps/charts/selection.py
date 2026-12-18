"""Query the live scope before grouping runs or paging their labels"""

from heapq import merge
from itertools import islice
from operator import itemgetter

from django.core.paginator import Paginator
from django.db.models import Count, Max, Q
from django.utils.functional import SimpleLazyObject

from apps.pages.object_storage import with_object_labels

from .analytics import ChartTotals, describe_object, summarize_object
from .projections import unpack_summary

MAX_QUERY_GROUPS = 400
MAX_QUERY_BYTES = 128 * 1024


class ChartSelection:
    """Use one database group per identical summary and retain original object weights"""

    def __init__(self, objects, matches=None, *, list_only=False):
        self.objects = objects.order_by("-uploaded_at", "-pk")
        self.matches = matches
        self.stats = ChartTotals()
        self.pending = set()
        self.selected = set()
        self.selected_bytes = 0
        self.base_count = self.total = 0
        if list_only:
            self.base_count = self.total = objects.count()
            return

        for group in self._groups():
            payload = group["chart_summary"]
            summary = unpack_summary(payload) if payload is not None else group["summary"]
            self._add(summary, group["weight"], payload)

    def _groups(self):
        """Preserve newest label spelling while unprepared records are still being indexed"""
        groups = self.objects.values("chart_summary").annotate(
            weight=Count("pk"), recent=Max("uploaded_at"), last_id=Max("pk"),
        ).order_by("-recent", "-last_id").iterator(chunk_size=256)
        for group in groups:
            if group["chart_summary"] is None:
                # All missing profiles share one SQL group. Interleave them with prepared
                # groups in date order without ever loading the whole backlog at once.
                pending = self.objects.filter(chart_summary__isnull=True).only("data", "access_type", "uploaded_at")
                legacy = ({"chart_summary": None, "summary": summarize_object(obj), "weight": 1,
                           "recent": obj.uploaded_at, "last_id": obj.pk} for obj in pending.iterator(chunk_size=1))
                yield from merge(groups, legacy, key=itemgetter("recent", "last_id"), reverse=True)
                return
            yield group

    def _add(self, summary, count, payload):
        self.base_count += count
        if self.matches and not self.matches(summary):
            return
        self.total += count
        self.stats.add(summary, count)
        if not self.matches:
            return
        if payload is None:
            self.pending.add(summary["id"])
        elif self.selected is not None:
            self.selected.add(bytes(payload))
            self.selected_bytes += len(payload)
        if self.selected is not None and (
            self.selected_bytes > MAX_QUERY_BYTES or len(self.selected) + len(self.pending) > MAX_QUERY_GROUPS
        ):
            # Switch to an ordered pass instead of retaining every unique profile.
            self.selected = None

    def page(self, number):
        """Keep list ordering independent of the order of the statistical groups"""
        page = Paginator(range(self.total), 10).get_page(number)
        start = page.start_index() - 1
        # The overview only needs navigation. It never needs a list of object titles.
        page.object_list = SimpleLazyObject(lambda: self._rows(start, start + 10)) if self.total else []
        return page

    def _matching_ids(self, objects):
        for pk, payload in objects.values_list("pk", "chart_summary").iterator(chunk_size=256):
            if (pk in self.pending if payload is None else self.matches(unpack_summary(payload))):
                yield pk

    def _rows(self, start, stop):
        objects = self.objects
        if self.matches and self.total != self.base_count:
            if self.selected is not None:
                objects = objects.filter(Q(chart_summary__in=self.selected) |
                                         Q(chart_summary__isnull=True, pk__in=self.pending))
            else:
                # Read from the closer end, then fetch the visible rows in normal order.
                ordered = objects
                if start + stop > self.total:
                    ordered = objects.reverse()
                    start, stop = max(self.total - stop, 0), self.total - start
                ids = list(islice(self._matching_ids(ordered), start, stop))
                objects = objects.filter(pk__in=ids)
                start, stop = 0, len(ids)
        rows = with_object_labels(objects).values("pk", "access_type", "chart_summary", "object_labels")[start:stop]
        listed = []
        for row in rows.iterator(chunk_size=1):
            pk = row["pk"]
            if row["chart_summary"] is None:
                obj = self.objects.filter(pk=pk).only("data", "access_type").first()
                if obj is None:
                    continue
                summary = summarize_object(obj)
            else:
                summary = unpack_summary(row["chart_summary"])
            if self.matches and not self.matches(summary):
                continue
            listed.append(describe_object(summary, pk, row["object_labels"], row["access_type"]))
        return listed
