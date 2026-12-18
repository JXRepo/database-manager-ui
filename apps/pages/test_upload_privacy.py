"""Protect the access decision through parsing, validation and commit"""

import json
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import strip_tags

from apps.dyn_api.helpers import REQUIRED_TOP_LEVEL_FIELDS

from .models import DataNotification, JSONData
from .upload_services import (
    PreparedJSONData, UploadResourceLimitError, canonical_json_size, save_prepared_json_data,
)
from .upload_test_data import valid_upload_object


class UploadPrivacyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("materials-lab")
        cls.reader = User.objects.create_user("colleague")
        cls.inactive = User.objects.create_user("former", is_active=False)

    def setUp(self):
        self.client.force_login(self.owner)

    def submit(self, *payloads, follow=True):
        files = [
            SimpleUploadedFile(f"{i}.json", data if isinstance(data, bytes) else json.dumps(data).encode())
            for i, data in enumerate(payloads)
        ]
        return self.client.post(reverse("upload_json"), {"file": files}, follow=follow)

    def test_downloadable_example_stores_two_independent_private_objects_with_original_samples(self):
        page = self.client.get(reverse("upload_json"))
        path = "assets/examples/private-example.json"
        url = reverse("download_example_json")
        self.assertContains(page, f'href="{url}"')
        self.assertContains(Client().get("/"), f'href="{url}"')
        for field in REQUIRED_TOP_LEVEL_FIELDS:
            self.assertContains(page, f"<code>{field}</code>")
        samples = json.loads(Path(finders.find(path)).read_bytes())
        self.assertEqual(len(samples), 2)
        download = Client().get(url)
        self.assertEqual(download["Content-Disposition"], 'attachment; filename="private-example.json"')
        self.assertIn("no-store", download["Cache-Control"])
        self.assertEqual(self.client.post(url).status_code, 405)
        self.submit(download.content)
        records = list(JSONData.objects.filter(owner=self.owner).order_by("pk"))
        self.assertEqual(len(records), 2)
        self.assertEqual([obj.data for obj in records], download.json())
        self.assertEqual(len({record.data["identifier"] for record in records}), 2)
        for obj, original in zip(records, samples):
            self.assertEqual(original["title"], f"Synthetic example at {original['global_temperature']} K")
            self.assertTrue(obj.data["identifier"])
            self.assertEqual(obj.data, {**original, "identifier": obj.data["identifier"]})
            self.assertEqual(obj.access_type, "c")
            self.assertFalse(obj.shared_users.exists())
        self.assertFalse(DataNotification.objects.exists())

    def test_two_accounts_can_try_the_example_without_bypassing_duplicate_checks(self):
        """A new download can coexist with another user's private practice records"""
        first = self.client.get(reverse("download_example_json"))
        self.submit(first.content)
        self.client.force_login(self.reader)
        second = self.client.get(reverse("download_example_json"))
        self.submit(second.content)
        self.assertEqual(JSONData.objects.filter(owner=self.owner, access_type="c").count(), 2)
        self.assertEqual(JSONData.objects.filter(owner=self.reader, access_type="c").count(), 2)
        identifiers = {item["identifier"] for item in first.json() + second.json()}
        self.assertEqual(len(identifiers), 4)
        self.submit(first.content)
        self.submit(second.content)
        self.assertEqual(JSONData.objects.count(), 4)
        self.assertFalse(DataNotification.objects.exists())

    def test_mixed_public_and_private_in_either_order_cannot_publish_neighbors(self):
        for entries in (["all", "c"], [{"access_type": "c"}, {"access_type": "all"}],
                        [{"all": True}, {"username": "colleague"}]):
            with self.subTest(entries=entries):
                page = self.submit([valid_upload_object(identifier="neighbor"),
                                    valid_upload_object(identifier="mixed", shared_with=entries)])
                self.assertFalse(JSONData.objects.exists())
                self.assertFalse(DataNotification.objects.exists())
                self.assertContains(page, "cannot combine public and private")

    def test_duplicate_keys_cannot_overwrite_permissions_or_scientific_data(self):
        sample = valid_upload_object(identifier="duplicate", shared_with=[{"access_type": "c"}])
        encoded = json.dumps(sample).encode()
        duplicate_access = encoded.replace(b'"access_type": "c"', b'"access_type":"c","access_type":"all"')
        duplicate_result = encoded[:-1] + b', "measurements":{"units":"MPa","units":"Pa"}}'
        page = self.submit(duplicate_access, duplicate_result, valid_upload_object(identifier="safe"))
        self.assertEqual(list(JSONData.objects.values_list("data__identifier", flat=True)), ["safe"])
        self.assertContains(page, "Duplicate JSON keys")

    def test_batch_checks_use_bounded_lookups_and_keep_each_notification(self):
        records = [valid_upload_object(
            identifier=f"batch-{i}", shared_with=[{"username": self.reader.username}],
        ) for i in range(12)]
        with CaptureQueriesContext(connection) as captured:
            self.submit(records, follow=False)
        self.assertEqual(JSONData.objects.count(), 12)
        self.assertEqual(DataNotification.objects.filter(recipient=self.reader).count(), 12)
        selects = [row["sql"].lower() for row in captured if row["sql"].startswith("SELECT")]
        self.assertLessEqual(sum("identifier_lookup" in sql for sql in selects), 4)
        self.assertEqual(sum("auth_user" in sql and "'colleague'" in sql for sql in selects), 1)

    def test_legacy_record_without_lookup_still_blocks_the_entire_file(self):
        old = JSONData.objects.create(owner=self.reader, data={"identifier": "older"})
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE pages_jsondata SET identifier_lookup = '', hdf5_payload = NULL WHERE id = %s",
                [old.pk],
            )
        page = self.submit([valid_upload_object(identifier="adjacent"), valid_upload_object(identifier="older")])
        self.assertContains(page, "already exists")
        self.assertFalse(JSONData.objects.filter(owner=self.owner).exists())

    def test_nul_characters_receive_file_feedback_instead_of_database_errors(self):
        page = self.submit(valid_upload_object(identifier="unusable\0id"),
                           valid_upload_object(identifier="second", title="bad\0title"),
                           valid_upload_object(identifier="safe"))
        self.assertEqual(list(JSONData.objects.values_list("data__identifier", flat=True)), ["safe"])
        self.assertNotContains(page, "\0")
        self.assertContains(page, "Invalid text encoding")

    def test_ambiguous_disabled_and_non_text_recipients_are_never_granted_access(self):
        User.objects.create_user("COLLEAGUE")
        User.objects.create_user("1234")
        User.objects.create_user("None")
        for value in ("Colleague", "former", 1234, None):
            with self.subTest(value=value):
                self.submit(valid_upload_object(identifier="restricted", shared_with=[{"username": value}]))
                self.assertFalse(JSONData.objects.exists())
                self.assertFalse(DataNotification.objects.exists())

    def test_sharing_form_only_grants_one_active_account_and_removes_real_grants(self):
        obj = JSONData.objects.create(owner=self.owner, data={"title": "Experiment"})
        url = reverse("json_data_sharing", args=[obj.pk])
        User.objects.create_user("COLLEAGUE")
        for name in ("former", "colleague"):
            self.client.post(url, {"action": "add_user", "share_user": name})
        self.assertFalse(obj.shared_users.exists())
        self.assertFalse(DataNotification.objects.exists())
        obj.shared_users.add(self.reader)
        for value in ("not-a-number", "9" * 100, str(self.inactive.pk), ""):
            with self.subTest(value=value):
                self.assertEqual(self.client.post(url, {"action": "remove_user", "user_id": value}).status_code, 404)
                self.assertTrue(obj.shared_users.filter(pk=self.reader.pk).exists())

    def test_pending_shares_cannot_follow_renamed_or_disabled_accounts(self):
        data = valid_upload_object(identifier="late", shared_with=[{"username": self.reader.username}])
        record = PreparedJSONData(data, "c", (self.reader,), canonical_json_size(data))
        for changes in ({"username": "renamed"}, {"username": self.reader.username, "is_active": False}):
            with self.subTest(changes=changes):
                User.objects.filter(pk=self.reader.pk).update(**changes)
                with self.assertRaises(UploadResourceLimitError):
                    save_prepared_json_data(self.owner, [record])
                self.assertFalse(JSONData.objects.exists())
                self.assertFalse(DataNotification.objects.exists())

    def test_inactive_upload_owner_cannot_finish_saving_a_queued_record(self):
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        data = valid_upload_object(identifier="queued")
        with self.assertRaises(UploadResourceLimitError):
            save_prepared_json_data(self.owner, [PreparedJSONData(data, "c", (), canonical_json_size(data))])
        self.assertFalse(JSONData.objects.exists())

    def test_unique_case_insensitive_share_keeps_original_metadata(self):
        data = valid_upload_object(identifier="valid-shared", shared_with=[{"username": "COLLeague"}])
        self.submit(data)
        obj = JSONData.objects.get(owner=self.owner)
        self.assertEqual(obj.data, data)
        self.assertEqual(obj.access_type, "c")
        self.assertEqual(list(obj.shared_users.all()), [self.reader])
        self.assertEqual(DataNotification.objects.get().recipient, self.reader)

    def test_upload_explains_visibility_and_accounts_only_for_the_owners_logical_usage(self):
        JSONData.objects.create(owner=self.owner, data={"title": "Mine"}, size_bytes=2 * 1024**2)
        JSONData.objects.create(owner=self.reader, data={"title": "Other"}, size_bytes=4 * 1024**2)
        page = self.client.get(reverse("upload_json"))
        rendered = strip_tags(page.content.decode())
        self.assertIn("2 MiB used", rendered)
        self.assertContains(page, "shared_with")
        self.assertContains(page, "all signed in users")
        self.assertNotIn("4 MiB used", rendered)

    @override_settings(UPLOAD_SITE_QUOTA_BYTES=2048)
    def test_optional_site_quota_counts_other_owners_and_keeps_each_file_atomic(self):
        JSONData.objects.create(owner=self.reader, data={"title": "Existing"}, size_bytes=2040)
        page = self.submit(valid_upload_object(identifier="new"))
        self.assertContains(page, "site storage limit")
        self.assertFalse(JSONData.objects.filter(owner=self.owner).exists())
        self.assertFalse(DataNotification.objects.exists())

    @override_settings(PILOT_MAX_UPLOAD_REQUEST_BYTES=1024)
    def test_multipart_limit_runs_before_parsing_or_staging_even_with_csrf(self):
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.owner)
        for url in (reverse("upload_json"), reverse("upload_jobs")):
            with self.subTest(url=url), patch("django.http.request.HttpRequest.parse_file_upload") as parser:
                parser.side_effect = AssertionError("Upload parsing started before the size check")
                result = guarded.post(url, {"file": SimpleUploadedFile("example.json", b"x" * (2 * 1024**2))},
                                      HTTP_ACCEPT="application/x-ndjson")
                self.assertEqual(result.status_code, 413)
                self.assertIn("error", result.json())
                self.assertIn("no-store", result.headers["Cache-Control"])
                parser.assert_not_called()

    def test_anonymous_multipart_does_not_spool_private_uploads(self):
        client = Client(enforce_csrf_checks=True)
        with patch("django.http.request.HttpRequest.parse_file_upload") as parser:
            parser.side_effect = AssertionError("Signed out upload was spooled")
            for url in (reverse("upload_json"), reverse("upload_jobs")):
                response = client.post(url, {"file": SimpleUploadedFile("sample.json", b"{}")})
                self.assertEqual(response.status_code, 302)
            parser.assert_not_called()

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=1024)
    def test_attachments_cannot_bypass_size_checks_on_non_upload_routes(self):
        with patch("django.http.request.HttpRequest.parse_file_upload") as parser:
            parser.side_effect = AssertionError("Unexpected attachment was spooled")
            response = self.client.post(reverse("account_settings"), {"other": SimpleUploadedFile("file", b"x"*2048)})
            self.assertEqual(response.status_code, 413)
            parser.assert_not_called()
