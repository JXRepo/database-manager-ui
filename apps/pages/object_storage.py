"""Keep HDF5 objects and their small database projections in the same row"""

import hashlib
import json

from django.db import connections, models
from django.db.models.expressions import Col
from django.db.models.functions import Cast, Coalesce, MD5

from apps.dyn_api.metadata_compat import field_value, identifier_lookup
from .object_hdf5 import ObjectStorageError, decode_object, encode_object


STORAGE_FIELDS = ("hdf5_payload", "source_json_bytes", "source_json_digest", "identifier_lookup", "chart_summary")


def check_storage_update(fields):
    """Prevent partial updates from separating the image from its read guards"""
    if fields and "data" not in fields and not set(STORAGE_FIELDS).isdisjoint(fields):
        raise ValueError("Update data to change its storage fields.")


def lookup_fields(data):
    """Keep only the recognized identifier and title for labels and SQL lookups"""
    return {key: value for key in ("identifier", "title") if (value := field_value(data, key)) is not None}


def with_object_labels(queryset, *, prefix=""):
    """Read the plain JSON column for labels without fetching a compressed image"""
    labels = models.ExpressionWrapper(models.F(prefix + "data"), output_field=models.JSONField())
    return queryset.defer(
        prefix + "data", prefix + "hdf5_payload", prefix + "collection_summary", prefix + "chart_summary",
    ).annotate(object_labels=labels)


def object_fields(data):
    """Calculate read budgets and saved analysis fingerprints before compression"""
    # Match the original Django JSON serialization independently of the compact quota.
    try:
        raw = json.dumps(data, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, OverflowError, RecursionError) as error:
        raise ObjectStorageError("Could not serialize the data object.") from error
    fields = {
        "source_json_bytes": len(raw),
        "source_json_digest": hashlib.md5(raw, usedforsecurity=False).hexdigest(),
        "identifier_lookup": identifier_lookup(field_value(data, "identifier")),
    }
    del raw
    fields["hdf5_payload"] = encode_object(data)
    return fields


def source_bytes(using):
    """Measure legacy JSON in SQL and use the uncompressed length for encoded records"""
    postgres = connections[using].vendor == "postgresql"
    original = models.Func(
        Cast("data", models.TextField() if postgres else models.BinaryField()),
        function="OCTET_LENGTH" if postgres else "LENGTH", output_field=models.BigIntegerField(),
    )
    return Coalesce("source_json_bytes", original, output_field=models.BigIntegerField())


def source_digest():
    """Compare saved analyses with their original JSON representation"""
    return Coalesce(
        "source_json_digest", MD5(Cast("data", models.TextField())), output_field=models.CharField(),
    )


class ObjectColumn(Col):
    """Select the object once, leaving JSON key transforms on the lookup column"""

    def select_format(self, compiler, sql, params):
        """Use the same table alias for joins, deferred reads and values queries"""
        payload = self.target.model._meta.get_field("hdf5_payload").get_col(self.alias)
        image, args = compiler.compile(payload)
        if compiler.connection.vendor == "postgresql":
            sql = f"convert_to(({sql})::text, 'UTF8')"
        return f"COALESCE({image}, {sql})", [*args, *params]


class ObjectJSONField(models.JSONField):
    """Expose the complete document through the existing JSONData.data API"""

    def get_col(self, alias, output_field=None):
        return ObjectColumn(alias, self, output_field)

    def from_db_value(self, value, expression, connection):
        if isinstance(value, (bytes, memoryview)):
            # PostgreSQL converts legacy jsonb to UTF8 to match the bytea branch.
            if connection.vendor == "postgresql" and bytes(value[:1]) == b"{":
                value = bytes(value).decode("utf-8")
            else:
                return decode_object(value)
        return super().from_db_value(value, expression, connection)

    def pre_save(self, model_instance, add):
        data = getattr(model_instance, self.attname)
        # Historical models used by migrations do not run JSONData.save().
        if model_instance.__dict__.get("hdf5_payload") is None:
            return data
        return lookup_fields(data)
