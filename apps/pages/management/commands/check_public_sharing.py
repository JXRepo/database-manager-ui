"""Identify legacy public objects that need an owner's visibility review"""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef

from apps.pages.models import JSONData
from apps.pages.object_hdf5 import ObjectStorageError
from apps.pages.upload_services import sharing_entries


def _explicitly_public(data):
    """Recognize only unambiguous public sharing metadata"""
    if not isinstance(data, dict):
        return False
    conflicts = []
    entries, permissions = sharing_entries(data, conflicts=conflicts)
    return not conflicts and permissions == {"all"} and all(
        isinstance(entry, dict) and "username" not in entry for entry in entries
    )


class Command(BaseCommand):
    help = "Check public sharing metadata without changing any record. Print counts only by default."

    def add_arguments(self, parser):
        parser.add_argument("--show-ids", action="store_true", help="Include internal numeric row IDs for review.")

    def handle(self, *args, **options):
        grants = JSONData.shared_users.through.objects.filter(jsondata_id=OuterRef("pk"))
        rows = JSONData.objects.filter(access_type="all").annotate(
            has_grants=Exists(grants),
        ).values_list("pk", "data", "has_grants").order_by("pk")
        checked = flagged = 0
        try:
            for pk, data, has_grants in rows.iterator(chunk_size=1):
                checked += 1
                if has_grants or not _explicitly_public(data):
                    flagged += 1
                    if options["show_ids"]:
                        self.stdout.write(f"Review object {pk}.")
                del data
        except ObjectStorageError:
            raise CommandError("The audit stopped at an unreadable object. Check storage integrity.") from None
        self.stdout.write(f"Reviewed {checked} public objects. {flagged} need review.")
        if flagged:
            raise CommandError("Confirm visibility with the owners. No records were changed.")
