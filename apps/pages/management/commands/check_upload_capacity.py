"""Report aggregate storage budgets without exposing users or objects"""

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from apps.pages.upload_capacity import measure_capacity


class Command(BaseCommand):
    help = "Read the upload budgets and current usage without changing upload permissions."

    def handle(self, *args, **options):
        try:
            reading = measure_capacity()
        except DatabaseError:
            raise CommandError("Could not measure storage. Check database access.") from None
        if not reading.budgets:
            self.stdout.write("No site storage budget configured.")
            return
        for budget in reading.budgets:
            self.stdout.write(f"{budget.label} {budget.used} of {budget.limit} bytes ({budget.percent}%).")
        self.stdout.write(f"Current threshold {reading.level}%." if reading.level else "Below 70%.")
