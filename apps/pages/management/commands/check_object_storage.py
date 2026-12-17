"""Read stored research objects and compare a backup with a known baseline"""

import hashlib
import json
import re

from django.core.management.base import BaseCommand, CommandError
from django.db.models import ExpressionWrapper, F, JSONField

from apps.pages.models import JSONData
from apps.pages.object_hdf5 import ObjectStorageError, decode_object
from apps.pages.object_storage import lookup_fields


def _include(digest, value):
    """Frame each value so adjacent rows cannot have ambiguous boundaries"""
    if not isinstance(value, (bytes, memoryview)):
        value = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    digest.update(len(value).to_bytes(8, "big"))
    digest.update(value)


class Command(BaseCommand):
    """Check object contents and grants without publishing record details or changing rows"""

    help = "Check HDF5 readability and compare object data, owners and grants while writes are paused."

    def add_arguments(self, parser):
        scope = parser.add_mutually_exclusive_group(required=True)
        scope.add_argument("--all", action="store_true", help="Read every data object.")
        scope.add_argument("--limit", type=int, help="Check at most this number of consecutive objects.")
        parser.add_argument("--after-id", type=int, default=0, help="Continue a bounded check after this row.")
        parser.add_argument("--expect", help="Require a previous full SHA256 result from the same version.")
        parser.add_argument("--database", default="default")

    def handle(self, *args, **options):
        limit, after = options["limit"], options["after_id"]
        expected = options["expect"]
        if after < 0 or (limit is not None and limit <= 0) or (after and limit is None):
            raise CommandError("Use a positive --limit with a nonnegative --after-id.")
        if expected is not None and (limit is not None or not re.fullmatch(r"[a-fA-F0-9]{64}", expected)):
            raise CommandError("Use --expect with --all and a complete SHA256 digest.")

        using = options["database"]
        digest = hashlib.sha256(b"pages.object_storage.v1")
        # Select the actual SQL lookup separately from the binary payload.
        rows = JSONData.objects.using(using).filter(pk__gt=after).annotate(
            lookup=ExpressionWrapper(F("data"), output_field=JSONField()),
        ).order_by("pk").values_list(
            "pk", "size_bytes", "lookup", "hdf5_payload", "owner_id", "access_type", "uploaded_at",
            "source_json_bytes", "source_json_digest", "identifier_lookup", "collection_summary",
        )
        if limit is not None:
            rows = rows[:limit]

        count = encoded = logical = stored = grants = 0
        last = after
        for pk, size, lookup, image, owner, access, uploaded, *metadata in rows.iterator(chunk_size=1):
            try:
                if image is not None:
                    if lookup_fields(decode_object(image)) != lookup:
                        raise ObjectStorageError("Inconsistent object labels.")
                    encoded += 1
                    stored += len(image)
                elif not isinstance(lookup, dict):
                    raise ObjectStorageError("Invalid legacy object.")
                _include(digest, [pk, size, owner, access, uploaded.isoformat(), lookup, *metadata])
                _include(digest, image)
            except (ObjectStorageError, ValueError, TypeError, RecursionError):
                raise CommandError(f"Object {pk} failed the storage check. Verify the backup before continuing.") from None
            logical += size
            count += 1
            last = pk
            del lookup, image, metadata

        shares = JSONData.shared_users.through.objects.using(using).filter(
            jsondata_id__gt=after, jsondata_id__lte=last,
        ).order_by("jsondata_id", "user_id").values_list("jsondata_id", "user_id")
        _include(digest, "grants")
        for pair in shares.iterator(chunk_size=1000):
            _include(digest, pair)
            grants += 1

        result = digest.hexdigest()
        self.stdout.write(f"Objects {count}, HDF5 {encoded}, legacy {count - encoded}, grants {grants}.")
        self.stdout.write(f"{logical} logical bytes, {stored} HDF5 bytes.")
        if limit is not None:
            self.stdout.write(f"Last ID {last}.")
        self.stdout.write(f"SHA256 {result}")
        if expected is not None and result != expected.lower():
            raise CommandError("Storage does not match the baseline. Compare the source and restore before opening access.")
