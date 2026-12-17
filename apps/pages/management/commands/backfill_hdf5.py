"""Convert legacy JSON after deployment, independently of schema installation"""

import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.pages.models import JSONData
from apps.pages.object_hdf5 import ObjectStorageError, decode_object, encode_object
from apps.pages.object_storage import lookup_fields, source_bytes, source_digest


class Command(BaseCommand):
    """Convert each locked legacy object only after an exact HDF5 round trip"""

    help = "Convert existing JSON to HDF5 after all web and upload processes support it."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--all", action="store_true", help="Process every pending record.")
        group.add_argument("--limit", type=int, help="Process at most this many pending records.")
        parser.add_argument("--database", default="default")

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit is not None and limit <= 0:
            raise CommandError("Use a positive limit.")
        using = options["database"]
        pending = JSONData.objects.using(using).filter(hdf5_payload__isnull=True)
        upper = pending.order_by("-pk").values_list("pk", flat=True).first()
        last = completed = 0
        while upper is not None and (limit is None or completed < limit):
            with transaction.atomic(using=using):
                item = pending.filter(pk__gt=last, pk__lte=upper).select_for_update().order_by("pk").annotate(
                    original_size=source_bytes(using), original_digest=source_digest(),
                ).only("pk", "data").first()
                if item is None:
                    break
                last = item.pk
                try:
                    image = encode_object(item.data)
                    if json.dumps(decode_object(image)) != json.dumps(item.data):
                        raise ObjectStorageError("Round trip mismatch.")
                except ObjectStorageError as error:
                    raise CommandError(f"Object {item.pk} failed conversion. No change to this object.") from error
                # Preserve the original Study digest, quota, lookup, graph and sharing.
                # Bypass the normal data update path which invalidates derived fields.
                updated = JSONData._base_manager.using(using).filter(
                    pk=item.pk, hdf5_payload__isnull=True,
                ).update(
                    data=lookup_fields(item.data), hdf5_payload=image,
                    source_json_bytes=item.original_size, source_json_digest=item.original_digest,
                )
                completed += updated
                del item, image
        self.stdout.write(f"Converted {completed} objects. Remaining: {pending.count()}.")
