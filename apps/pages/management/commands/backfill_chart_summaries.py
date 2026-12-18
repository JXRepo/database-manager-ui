"""Prepare chart summaries for existing records without changing their source"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.charts.projections import build_chart_summary
from apps.pages.models import JSONData


class Command(BaseCommand):
    help = "Prepare missing chart summaries in restartable batches, one source object at a time."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--limit", type=int, default=100)
        group.add_argument("--all", action="store_true")
        parser.add_argument("--database", default="default")

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            raise CommandError("Use a positive object limit.")
        using = options["database"]
        pending = JSONData._base_manager.using(using).filter(chart_summary__isnull=True)
        last = prepared = 0
        upper = pending.order_by("-pk").values_list("pk", flat=True).first() or 0
        while last < upper and (options["all"] or prepared < limit):
            with transaction.atomic(using=using):
                item = pending.filter(pk__gt=last, pk__lte=upper).order_by("pk").select_for_update().only("data").first()
                if item is None:
                    break
                last = item.pk
                summary = build_chart_summary(item.data)
                # The row lock keeps this projection paired with the source we just read.
                prepared += pending.filter(pk=last).update(chart_summary=summary)
                del item
        self.stdout.write(f"Prepared {prepared} chart summaries. {pending.count()} records still need summaries.")
