"""Verify the site reserve independently of any user's storage allowance"""

import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import DatabaseError, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from .models import DataNotification, JSONData, UploadCapacityState, UploadJob
from .registration_test_helpers import TEST_EMAIL, TEST_MAIL, verify_signup
from .upload_capacity import database_bytes, refresh_capacity
from .upload_services import PreparedJSONData, UploadQuotaExceeded, save_prepared_json_data
from .upload_test_data import valid_upload_object


@override_settings(UPLOAD_DATABASE_CAPACITY_BYTES=None, UPLOAD_SITE_QUOTA_BYTES=10_000)
class UploadCapacityTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("member", date_joined=timezone.now() - timedelta(days=1))
        self.operator = User.objects.create_superuser("operator")
        self.record = JSONData.objects.create(
            owner=self.member, data={"identifier": "stored", "title": "Private record"}, size_bytes=6999,
        )
        self.client.force_login(self.member)

    def usage(self, size):
        JSONData.objects.filter(pk=self.record.pk).update(size_bytes=size)

    def prepare(self, name, size):
        return PreparedJSONData({"identifier": name}, "c", (self.operator,), size)

    def file(self):
        data = json.dumps(valid_upload_object(identifier="new")).encode()
        return SimpleUploadedFile("sample.json", data, content_type="application/json")

    def test_warning_is_visible_only_to_operators_and_logged_once_per_transition(self):
        self.assertEqual(refresh_capacity().level, 0)
        self.usage(7000)
        with self.assertLogs("apps.pages.upload_capacity", "WARNING") as logs:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(refresh_capacity().level, 70)
                self.assertEqual(refresh_capacity().level, 70)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("70%", logs.output[0])
        self.assertNotIn("Private record", logs.output[0])
        self.assertNotContains(self.client.get(reverse("upload_json")), "Request more storage")
        self.client.force_login(self.operator)
        for page in ("upload_json", "search", "admin:index"):
            response = self.client.get(reverse(page))
            self.assertContains(response, "Request more storage")
            self.assertNotContains(response, "Private record")
            if page != "search":
                self.assertContains(response, "Stored JSON 70%")
        self.usage(6999)
        self.assertNotContains(self.client.get(reverse("upload_json")), "Request more storage")

    def test_cutoff_persists_through_escalation_and_resets_after_recovery(self):
        self.usage(8999)
        self.assertEqual(refresh_capacity().level, 70)
        self.usage(9000)
        first = refresh_capacity()
        self.assertEqual(first.level, 90)
        self.assertIsNotNone(first.restricted_since)
        new = User.objects.create_user("recent", date_joined=first.restricted_since)
        self.assertFalse(first.pause_for(self.member))
        self.assertTrue(first.pause_for(new))
        self.usage(9499)
        self.assertFalse(refresh_capacity().pause_for(self.member))
        self.usage(9500)
        paused = refresh_capacity()
        self.assertEqual(paused.level, 95)
        self.assertTrue(paused.pause_for(self.member))
        self.assertTrue(paused.pause_for(self.operator))
        self.usage(9000)
        self.assertTrue(refresh_capacity().pause_for(new))
        self.assertEqual(UploadCapacityState.objects.get().restricted_since, first.restricted_since)
        self.usage(8999)
        self.assertFalse(refresh_capacity().pause_for(new))
        self.assertIsNone(UploadCapacityState.objects.get().restricted_since)
        self.usage(9000)
        self.assertFalse(refresh_capacity().pause_for(new))

    def test_preexisting_member_can_save_at_ninety_and_pause_at_exactly_ninety_five(self):
        self.usage(8999)
        save_prepared_json_data(self.member, [self.prepare("reach90", 1)])
        self.assertEqual(UploadCapacityState.objects.get().level, 90)
        new = User.objects.create_user("new")
        with self.assertRaisesMessage(UploadQuotaExceeded, "new accounts"):
            save_prepared_json_data(new, [self.prepare("late", 1)])
        save_prepared_json_data(self.member, [self.prepare("reach95", 500)])
        self.assertEqual(UploadCapacityState.objects.get().level, 95)
        self.assertEqual(DataNotification.objects.count(), 2)
        with self.assertRaisesMessage(UploadQuotaExceeded, "paused"):
            save_prepared_json_data(self.member, [self.prepare("late2", 1)])
        self.assertEqual(JSONData.objects.count(), 3)

    def test_rejects_file_that_would_consume_the_reserve_without_partial_grants(self):
        self.usage(9400)
        with self.assertRaisesMessage(UploadQuotaExceeded, "site storage limit"):
            save_prepared_json_data(self.member, [self.prepare("fits", 99), self.prepare("extra", 2)])
        self.assertEqual(JSONData.objects.count(), 1)
        self.assertFalse(DataNotification.objects.exists())

    def test_pause_precedes_spooling_and_allows_downloads_and_status(self):
        self.usage(9500)
        page = self.client.get(reverse("upload_json"))
        self.assertContains(page, "Uploads are paused")
        self.assertContains(page, "<fieldset disabled")
        self.assertNotContains(page, "Click or drag")
        self.assertContains(page, "Refresh upload status")
        with patch("django.http.request.HttpRequest.parse_file_upload", side_effect=AssertionError("parsed")):
            for endpoint in ("upload_json", "upload_jobs"):
                response = self.client.post(reverse(endpoint), {"file": self.file()},
                                            HTTP_ACCEPT="application/x-ndjson")
                self.assertEqual(response.status_code, 409)
                self.assertIn("paused", response.json()["error"])
            normal = self.client.post(reverse("upload_json"), {"file": self.file()}, follow=True)
            self.assertContains(normal, "Uploads are paused")
        self.assertFalse(UploadJob.objects.exists())
        self.assertEqual(self.client.get(reverse("upload_jobs")).status_code, 200)
        self.assertEqual(self.client.get(reverse("search")).status_code, 200)
        self.assertEqual(self.client.get(reverse("json_data_export", args=[self.record.pk])).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("register")).status_code, 200)
        self.assertEqual(self.client.post(reverse("upload_json"), {"file": self.file()}).status_code, 302)

    def test_new_account_sees_clear_message_and_regains_access_on_expansion(self):
        self.usage(9000)
        refresh_capacity()
        user = User.objects.create_user("late")
        self.client.force_login(user)
        page = self.client.get(reverse("upload_json"))
        self.assertContains(page, "new accounts")
        self.assertNotContains(page, "Request more storage")
        self.assertNotContains(page, "Private record")
        self.assertEqual(self.client.post(reverse("upload_jobs"), {"file": self.file()}).status_code, 409)
        with self.settings(UPLOAD_SITE_QUOTA_BYTES=100_000):
            self.assertNotContains(self.client.get(reverse("upload_json")), "new accounts")
            self.client.post(reverse("upload_json"), {"file": self.file()})
        self.assertEqual(JSONData.objects.filter(owner=user).count(), 1)

    @override_settings(**TEST_MAIL)
    def test_registration_during_pressure_does_not_depend_on_the_worker_poll(self):
        self.client.logout()
        verify_signup(self, self.client)
        self.usage(9000)
        response = self.client.post(reverse("register"), {
            "username": "recent", "email": TEST_EMAIL,
            "password1": "Private&LocalTest557!", "password2": "Private&LocalTest557!",
        })
        self.assertRedirects(response, reverse("search"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("upload_json")), "paused for new accounts")
        self.assertEqual(self.client.get(reverse("search")).status_code, 200)
        self.assertEqual(self.client.get(reverse("json_data_export", args=[self.record.pk])).status_code, 404)
        self.client.logout()
        self.assertContains(self.client.get(reverse("register")), "paused for new accounts")

    @override_settings(**TEST_MAIL)
    def test_registration_remains_available_during_a_complete_upload_pause(self):
        self.client.logout()
        self.usage(9500)
        refresh_capacity()
        verify_signup(self, self.client)
        response = self.client.post(reverse("register"), {
            "username": "newreader", "email": TEST_EMAIL,
            "password1": "Private&LocalTest557!", "password2": "Private&LocalTest557!",
        })
        self.assertRedirects(response, reverse("search"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("upload_json")), "Uploads are paused")
        self.assertTrue(User.objects.filter(username="newreader", is_active=True).exists())

    @override_settings(UPLOAD_DATABASE_CAPACITY_BYTES=1_000_000)
    def test_more_restrictive_budget_wins_and_unknown_database_usage_stops_only_uploads(self):
        with patch("apps.pages.upload_capacity.database_bytes", return_value=950_000):
            self.assertEqual(refresh_capacity().level, 95)
        self.usage(9000)
        with patch("apps.pages.upload_capacity.database_bytes", return_value=500_000):
            self.assertEqual(refresh_capacity().level, 90)
        with patch("apps.pages.upload_capacity.database_bytes", side_effect=DatabaseError("secret details")):
            response = self.client.post(reverse("upload_jobs"), {"file": self.file()})
            self.assertEqual(response.status_code, 409)
            self.assertNotIn("secret", response.content.decode())
            self.assertContains(self.client.get(reverse("upload_json")), "temporarily unavailable")
            self.assertEqual(self.client.get(reverse("search")).status_code, 200)
            with self.assertRaisesMessage(UploadQuotaExceeded, "temporarily unavailable"):
                save_prepared_json_data(self.member, [self.prepare("unchecked", 1)])

    @override_settings(UPLOAD_DATABASE_CAPACITY_BYTES=1_000_000, UPLOAD_SITE_QUOTA_BYTES=None)
    def test_database_growth_including_indexes_is_checked_before_commit(self):
        with patch("apps.pages.upload_capacity.database_bytes", side_effect=[100_000, 950_001]):
            with self.assertRaisesMessage(UploadQuotaExceeded, "site storage limit"):
                save_prepared_json_data(self.member, [self.prepare("would-overflow", 1)])
        self.assertEqual(JSONData.objects.count(), 1)
        self.assertFalse(DataNotification.objects.exists())

    def test_real_database_size_is_read_from_the_connected_database(self):
        self.assertIn(connection.vendor, ("sqlite", "postgresql"))
        self.assertGreater(database_bytes(), 0)

    @override_settings(UPLOAD_DATABASE_CAPACITY_BYTES=1_000_000)
    def test_operator_command_reports_both_budgets_without_writes_or_research_data(self):
        output = StringIO()
        with patch("apps.pages.upload_capacity.database_bytes", return_value=949_999):
            call_command("check_upload_capacity", stdout=output)
        self.assertIn("Database 949999 of 1000000 bytes", output.getvalue())
        self.assertIn("Stored JSON 6999 of 10000 bytes", output.getvalue())
        self.assertIn("90%", output.getvalue())
        self.assertNotIn("Private record", output.getvalue())
        self.assertFalse(UploadCapacityState.objects.exists())


@override_settings(UPLOAD_DATABASE_CAPACITY_BYTES=None, UPLOAD_SITE_QUOTA_BYTES=10_000)
class ConcurrentStorageTests(TransactionTestCase):
    def test_upload_worker_reports_pressure_even_without_a_submission(self):
        member = User.objects.create_user("member")
        JSONData.objects.create(owner=member, data={"identifier": "stored"}, size_bytes=7000)
        with self.settings(UPLOAD_INSTANCE_ID=str(uuid.uuid4())):
            call_command("process_upload_jobs", once=True, stdout=StringIO())
        self.assertEqual(UploadCapacityState.objects.get().level, 70)

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_accounts_cannot_both_claim_the_last_available_space(self):
        members = [User.objects.create_user(name) for name in ("left", "right")]
        JSONData.objects.create(owner=members[0], data={"identifier": "existing"}, size_bytes=9400)
        refresh_capacity()
        gate = threading.Barrier(2)

        def claim(owner):
            try:
                item = PreparedJSONData({"identifier": owner.username}, "c", (), 100)
                gate.wait(timeout=10)
                save_prepared_json_data(owner, [item])
                return "saved"
            except UploadQuotaExceeded:
                return "paused"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(claim, user) for user in members]
            self.assertCountEqual([future.result(timeout=15) for future in requests], ["saved", "paused"])
        self.assertEqual(JSONData.objects.count(), 2)
        self.assertEqual(UploadCapacityState.objects.get().level, 95)
