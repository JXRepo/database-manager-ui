from decimal import Decimal

from django import template
from django.conf import settings
from django.db import DatabaseError
from django.db.models import Sum

from apps.dyn_api.helpers import REQUIRED_TOP_LEVEL_FIELDS

from ..models import JSONData


register = template.Library()


def _binary_size(size_bytes, *, rounded=False):
    """
    Format a configured byte allowance with explicit binary units

    Parameters
    ----------
    size_bytes : int
        Configured maximum number of bytes.
    rounded : bool
        Round current usage to two decimals while retaining exact limits.

    Returns
    -------
    str
        Exact allowance expressed in GiB, MiB, KiB, or bytes.
    """
    for divisor, unit in ((1024 ** 3, "GiB"), (1024 ** 2, "MiB"), (1024, "KiB")):
        if size_bytes >= divisor:
            value = Decimal(size_bytes) / divisor
            if rounded:
                value = value.quantize(Decimal("0.01"))
            return f"{value.normalize():f} {unit}"
    return f"{size_bytes} bytes"


def usage_label(owner_id):
    """Report committed personal usage without making feedback depend on a second read"""
    try:
        used = JSONData.objects.filter(owner_id=owner_id).aggregate(total=Sum("size_bytes"))["total"] or 0
    except DatabaseError:
        return ""
    return _binary_size(used, rounded=True)


@register.simple_tag
def upload_limits(user=None):
    """
    Read current upload allowances for the upload page

    Reading settings during rendering keeps the visible limits aligned with
    the validators when deployments change their allowances.

    Returns
    -------
    dict
        Counts and readable sizes and durations for the upload limits section.
    """
    rate = settings.PILOT_RATE_LIMITS["upload"]
    return {
        "required_fields": REQUIRED_TOP_LEVEL_FIELDS,
        "usage": usage_label(user.pk) if getattr(user, "is_authenticated", False) else "",
        "max_files": settings.PILOT_MAX_UPLOAD_FILES,
        "file_bytes": settings.PILOT_MAX_UPLOAD_FILE_BYTES,
        "request_bytes": settings.PILOT_MAX_UPLOAD_REQUEST_BYTES,
        "file_size": _binary_size(settings.PILOT_MAX_UPLOAD_FILE_BYTES),
        "combined_size": _binary_size(settings.PILOT_MAX_UPLOAD_REQUEST_BYTES),
        "max_objects": f"{settings.PILOT_MAX_UPLOAD_OBJECTS:,}",
        "max_depth": settings.PILOT_MAX_JSON_DEPTH,
        "stored_size": _binary_size(settings.PILOT_MAX_USER_JSON_BYTES),
        "attempts": rate["limit"],
        "window": _duration(rate["window_seconds"]),
        "background_enabled": bool(settings.UPLOAD_INSTANCE_ID),
        "processing_window": _duration(settings.UPLOAD_JOB_MAX_SECONDS),
    }


def _duration(seconds):
    """
    Format a configured duration without rounding

    Parameters
    ----------
    seconds : int
        Duration in whole seconds.

    Returns
    -------
    str
        Duration expressed in whole hours, minutes, or seconds.
    """
    seconds = int(seconds)
    for divisor, unit in ((3600, "hour"), (60, "minute"), (1, "second")):
        if seconds % divisor == 0:
            count = seconds // divisor
            return f"{count} {unit}{'' if count == 1 else 's'}"
