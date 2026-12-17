"""Keep a shared database reserve for accounts, browsing and recovery"""

import logging
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import JSONData, UploadCapacityState


logger = logging.getLogger(__name__)
UNAVAILABLE = "Uploads are temporarily unavailable because storage could not be checked. Try again later."
NO_ROOM = "This file may exceed the site storage limit. Submit fewer objects or contact the platform team."


def capacity_enabled():
    return bool(settings.UPLOAD_DATABASE_CAPACITY_BYTES or settings.UPLOAD_SITE_QUOTA_BYTES)


def database_bytes():
    """Measure the connected database, independently of the web server's temporary disk"""
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute("SELECT pg_database_size(current_database())")
            used = cursor.fetchone()[0]
        elif connection.vendor == "sqlite":
            cursor.execute("PRAGMA page_count")
            pages = cursor.fetchone()[0]
            cursor.execute("PRAGMA page_size")
            used = pages * cursor.fetchone()[0]
        else:
            raise DatabaseError("Unsupported database size measurement")
    if not isinstance(used, int) or used <= 0:
        raise DatabaseError("Invalid database size measurement")
    return used


@dataclass(frozen=True)
class Budget:
    """Compare usage to the matching capacity without rounding across a threshold"""

    label: str
    used: int
    limit: int

    @property
    def percent(self):
        return self.used * 100 // self.limit


@dataclass(frozen=True)
class Capacity:
    """Compare physical database bytes and logical JSON bytes only to their own budgets"""

    budgets: tuple[Budget, ...] = ()
    restricted_since: datetime | None = None

    @property
    def level(self):
        for threshold in (95, 90, 70):
            if any(budget.percent >= threshold for budget in self.budgets):
                return threshold
        return 0

    def over_reserve(self, incoming=0):
        return any((budget.used + incoming) * 100 > budget.limit * 95 for budget in self.budgets)

    def pause_for(self, user):
        if self.level >= 95:
            return ("Uploads are paused at the site storage limit. You can still browse and download data. "
                    "Try again after capacity becomes available.")
        if self.restricted_since and user.date_joined >= self.restricted_since:
            return ("Uploads are paused for new accounts while storage is limited. "
                    "You can still browse and download data.")
        return ""


def measure_capacity():
    """Read usage without changing the saved restriction or sending alerts"""
    budgets = []
    if settings.UPLOAD_DATABASE_CAPACITY_BYTES:
        budgets.append(Budget("Database", database_bytes(), settings.UPLOAD_DATABASE_CAPACITY_BYTES))
    if settings.UPLOAD_SITE_QUOTA_BYTES:
        used = JSONData.objects.aggregate(total=Sum("size_bytes", default=0))["total"]
        budgets.append(Budget("Stored JSON", used, settings.UPLOAD_SITE_QUOTA_BYTES))
    return Capacity(tuple(budgets))


def _announce(level):
    if level:
        logger.warning("Site storage reached the %s%% band. Request more storage and check database headroom.", level)
    else:
        logger.info("Site storage is below 70% again.")


def refresh_capacity():
    """Persist each transition once, retaining the cutoff until usage drops below 90%"""
    if not capacity_enabled():
        return Capacity()
    # Do not keep a state row locked throughout an ordinary upload transaction.
    previous = UploadCapacityState.objects.filter(pk=1).first()
    reading = measure_capacity()
    if reading.level == (previous.level if previous else 0):
        return Capacity(reading.budgets, previous.restricted_since if previous else None)

    with transaction.atomic():
        state, _ = UploadCapacityState.objects.select_for_update().get_or_create(pk=1)
        if state.level != (previous.level if previous else 0):
            # A different process changed the cutoff while we waited.
            reading = measure_capacity()
        if state.level != reading.level:
            if reading.level < 90:
                state.restricted_since = None
            elif state.restricted_since is None:
                state.restricted_since = timezone.now()
            state.level = reading.level
            state.save(update_fields=["level", "restricted_since"])
            transaction.on_commit(lambda: _announce(state.level))
        return Capacity(reading.budgets, state.restricted_since)


def check_capacity():
    """Keep a measurement failure local to upload admission and the operator log"""
    try:
        return refresh_capacity()
    except DatabaseError:
        logger.warning("Could not check site storage. Uploads are temporarily paused.")
        return None


def upload_pause(user):
    reading = check_capacity()
    return UNAVAILABLE if reading is None else reading.pause_for(user)


def new_uploads_paused():
    """Offer public signup guidance from the last check without scanning storage"""
    if not capacity_enabled():
        return False
    try:
        return UploadCapacityState.objects.filter(level__gte=90).exists()
    except DatabaseError:
        return True
