"""Prepare explicit graph matching evidence for old or directly updated records"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.dyn_api.metadata_compat import metadata_view
from apps.pages.collection_summary import build_collection_summary
from apps.pages.graph_facets import INDEX_VERSION, extract_facets
from apps.pages.models import GraphFacet, JSONData


class Command(BaseCommand):
    help = "Rebuild missing or outdated graph facets in restartable batches, one locked record at a time."

    def add_arguments(self, parser):
        scope = parser.add_mutually_exclusive_group()
        scope.add_argument("--limit", type=int, default=100)
        scope.add_argument("--all", action="store_true")
        parser.add_argument("--database", default="default")

    def handle(self, *args, **options):
        limit, using = options["limit"], options["database"]
        if limit < 1:
            raise CommandError("Use a positive --limit value.")
        records = JSONData.objects.using(using)
        pending = records.exclude(graph_index_version=INDEX_VERSION)
        upper = pending.order_by("-pk").values_list("pk", flat=True).first() or 0
        last = prepared = 0
        while last < upper:
            ids = pending.filter(pk__gt=last, pk__lte=upper).order_by("pk").values_list("pk", flat=True)
            batch = list(ids[:100 if options["all"] else limit])
            if not batch:
                break
            for pk in batch:
                with transaction.atomic(using=using):
                    obj = pending.filter(pk=pk).select_for_update().only("data", "collection_summary").first()
                    if obj is None:
                        continue
                    changes = {"graph_index_version": INDEX_VERSION}
                    if obj.collection_summary is None:
                        # Direct data updates also invalidate the title and comparison fields.
                        facets = []
                        changes["collection_summary"] = build_collection_summary(obj.data, graph_facets=facets)
                    else:
                        conflicts = []
                        data = metadata_view(obj.data, conflicts=conflicts)
                        facets = list(extract_facets(data, conflicts, obj.data))
                        del data
                    GraphFacet.store(using, {pk: facets}, replace=True)
                    records.filter(pk=pk).update(**changes)
                    prepared += 1
                    del obj
            last = batch[-1]
            if not options["all"]:
                break
        self.stdout.write(f"Indexed {prepared} records. {pending.count()} records still need graph indexing.")
