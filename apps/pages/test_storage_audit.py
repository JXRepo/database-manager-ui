"""Verify backup comparisons against original contents and current access"""

import io
import re

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from .models import JSONData
from .upload_services import canonical_json_size


class StorageAuditTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="private-owner")
        self.recipient = User.objects.create_user(username="private-viewer")
        data = {"identifier": "private-key", "title": "private-title", "nested": {"curve": [1.0, -0.5] * 500}}
        self.row = JSONData.objects.create(owner=self.owner, data=data, size_bytes=canonical_json_size(data))
        self.row.shared_users.add(self.recipient)
        legacy = {"identifier": "older", "title": "旧记录"}
        self.old = JSONData.objects.create(owner=self.owner, data=legacy, size_bytes=canonical_json_size(legacy))
        JSONData._base_manager.filter(pk=self.old.pk).update(
            data=legacy, hdf5_payload=None, source_json_digest=None, source_json_bytes=None,
        )

    def audit(self, *args):
        output = io.StringIO()
        call_command("check_object_storage", *args, stdout=output)
        text = output.getvalue()
        self.assertNotIn("private", text)
        self.assertNotIn("旧记录", text)
        return text

    def test_read_only_report_covers_mixed_storage_and_current_grants(self):
        with CaptureQueriesContext(connection) as queries:
            text = self.audit("--all")
        self.assertFalse(any(re.search(r"\b(?:INSERT|DELETE|UPDATE)\b", q["sql"]) for q in queries))
        self.assertIn("Objects 2, HDF5 1, legacy 1, grants 1", text)
        self.assertIn(f"{self.row.size_bytes + self.old.size_bytes} logical bytes", text)
        expected = re.search(r"SHA256 ([0-9a-f]{64})", text)[1]
        self.assertEqual(self.audit("--all", "--expect", expected), text)
        self.row.shared_users.clear()
        with self.assertRaisesMessage(CommandError, "does not match"):
            self.audit("--all", "--expect", expected)
        self.row.shared_users.add(self.recipient)
        self.assertEqual(self.audit("--all"), text)
        JSONData.objects.filter(pk=self.row.pk).update(access_type="all")
        with self.assertRaisesMessage(CommandError, "does not match"):
            self.audit("--all", "--expect", expected)

    def test_bounded_scan_does_not_skip_legacy_objects(self):
        first = self.audit("--limit", "1")
        self.assertIn("HDF5 1, legacy 0, grants 1", first)
        self.assertIn(f"Last ID {self.row.pk}", first)
        second = self.audit("--limit", "1", "--after-id", str(self.row.pk))
        self.assertIn("HDF5 0, legacy 1, grants 0", second)
        self.assertIn("Objects 0", self.audit("--limit", "1", "--after-id", str(self.old.pk)))
        call_command("backfill_hdf5", "--all", stdout=io.StringIO())
        self.assertIn("HDF5 2, legacy 0", self.audit("--all"))

    def test_corruption_and_inconsistent_lookup_stop_the_audit_without_private_diagnostics(self):
        for change in ({"data": {"title": "private-mismatch"}}, {"hdf5_payload": b"private-contents"}):
            with self.subTest(field=next(iter(change))):
                JSONData._base_manager.filter(pk=self.row.pk).update(**change)
                with self.assertRaises(CommandError) as error:
                    self.audit("--all")
                self.assertIn(f"Object {self.row.pk}", str(error.exception))
                self.assertNotIn("private", str(error.exception))

    def test_invalid_ranges_and_incomplete_checksums_are_rejected(self):
        for args in (("--limit", "0"), ("--limit", "-1"), ("--limit", "2", "--after-id", "-1"),
                     ("--all", "--after-id", "1"), ("--all", "--expect", "abc"),
                     ("--limit", "1", "--expect", "0" * 64)):
            with self.subTest(options=args), self.assertRaises(CommandError):
                self.audit(*args)
