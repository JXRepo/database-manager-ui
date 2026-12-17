"""Verify permission changes across user sessions, pages and attachments"""

from io import StringIO

from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import User
from django.core.management import call_command, CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import DataNotification, JSONData


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PrivateObjectTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("lab-owner", password="Local test phrase 7")
        cls.reader = User.objects.create_user("lab-reader", password="Separate test phrase 9")
        cls.record = JSONData.objects.create(
            owner=cls.owner, data={"identifier": "restricted-17", "title": "Unpublished measurement",
                                   "stress": {"stress_11": [1.01, 2.71]}},
        )
        cls.record.shared_users.add(cls.reader)
        cls.notice = DataNotification.objects.create(
            actor=cls.owner, recipient=cls.reader, data_object=cls.record, message="Shared restricted-17",
        )

    def setUp(self):
        self.client.force_login(self.reader)

    def test_visitors_get_data_handling_guidance_instead_of_a_prechecked_agreement(self):
        guest = Client()
        for route in ("index", "register", "login"):
            page = guest.get(reverse(route))
            self.assertContains(page, 'href="/data-and-privacy/"')
            self.assertNotContains(page, "I agree to all the Terms")
            self.assertNotContains(page, "customCheckc1")
            if route in {"register", "login"}:
                for field in page.context["form"]:
                    self.assertContains(page, f'for="{field.id_for_label}"')
        page = guest.get("/data-and-privacy/")
        for text in ("shared_with", "all signed in users", "download", "7 days", "cookies", "ORCID"):
            self.assertContains(page, text)
        self.assertNotContains(page, self.owner.username)
        self.assertNotContains(page, self.record.data["title"])
        self.assertContains(self.client.get(reverse("upload_json")), 'href="/data-and-privacy/"')
        self.assertContains(self.client.get("/data-and-privacy/"), reverse("account_settings"))

    def test_operator_can_count_ambiguous_public_records_without_exposing_or_changing_them(self):
        public = JSONData.objects.create(owner=self.owner, access_type="all", data={"Shared With": ["all"]})
        valid = StringIO()
        call_command("check_public_sharing", stdout=valid)
        self.assertIn("Reviewed 1 public objects. 0 need review.", valid.getvalue())
        cases = [
            {"shared_with": ["c", "all"]},
            {"shared_with": [{"access_type": "all", "username": "review-only"}]},
            {"shared_with": [{"access_type": "all"}], "shared-with": ["c"]},
            {"title": "Not confirmed for public release"},
        ]
        rows = [JSONData.objects.create(owner=self.owner, access_type="all", data=data) for data in cases]
        for show_ids in (False, True):
            output = StringIO()
            with self.assertRaises(CommandError):
                call_command("check_public_sharing", show_ids=show_ids, stdout=output)
            report = output.getvalue()
            self.assertIn("Reviewed 5 public objects. 4 need review.", report)
            self.assertNotIn("Not confirmed", report)
            self.assertNotIn("review-only", report)
            self.assertNotIn(self.owner.username, report)
            self.assertNotIn(f"Review object {public.pk}.", report)
            for row, original in zip(rows, cases):
                self.assertEqual(f"Review object {row.pk}." in report, show_ids)
                row.refresh_from_db()
                self.assertEqual(row.access_type, "all")
                self.assertEqual(row.data, original)

    def test_grant_and_history_disclose_usernames_but_never_account_emails(self):
        User.objects.filter(pk=self.reader.pk).update(email="private-reader@example.org")
        User.objects.filter(pk=self.owner.pk).update(email="private-owner@example.org")
        owner = Client()
        owner.force_login(self.owner)
        detail = reverse("json_data_detail", args=[self.record.pk])
        self.assertContains(owner.get(detail), self.reader.username)
        self.assertContains(self.client.get(reverse("share")), self.owner.username)
        for browser, address in ((owner, "private-reader@example.org"), (self.client, "private-owner@example.org")):
            for path in (detail, reverse("share"), reverse("notification_list"), reverse("search") + "?keyword=restricted"):
                with self.subTest(path=path, address=address):
                    self.assertNotContains(browser.get(path), address)

    def test_only_confirmed_owner_can_withdraw_public_access_and_preserve_original_metadata(self):
        source = {"identifier": "release-85", "title": "Public measurement", "shared_with": [{"access_type": "all"}]}
        row = JSONData.objects.create(owner=self.owner, access_type="all", data=source)
        # A legacy public record might also have a stale recipient list.
        row.shared_users.add(self.reader)
        owner = Client(enforce_csrf_checks=True)
        owner.force_login(self.owner)
        endpoint = reverse("json_data_sharing", args=[row.pk])
        detail = reverse("json_data_detail", args=[row.pk])
        download = reverse("json_data_export", args=[row.pk])
        payload = {"action": "make_private", "confirm_private": "yes"}
        self.assertNotContains(self.client.get(detail), "Make private")
        self.assertContains(owner.get(detail), "Make private")
        self.assertEqual(self.client.post(endpoint, payload).status_code, 404)
        self.assertEqual(owner.get(endpoint).status_code, 405)
        self.assertEqual(owner.post(endpoint, payload).status_code, 403)
        token = owner.cookies["csrftoken"].value
        owner.post(endpoint, {"action": "make_private", "csrfmiddlewaretoken": token})
        self.assertEqual(self.client.get(download).status_code, 200)
        page = owner.post(endpoint, {**payload, "csrfmiddlewaretoken": token}, follow=True)
        self.assertContains(page, "Original sharing metadata")
        self.assertNotContains(page, "Make private")
        row.refresh_from_db()
        self.assertEqual(row.access_type, "c")
        self.assertFalse(row.shared_users.exists())
        self.assertEqual(row.data, source)
        self.assertJSONEqual(owner.get(download).content, source)
        for name in ("json_data_detail", "json_data_export", "object_knowledge_graph"):
            self.assertEqual(self.client.get(reverse(name, args=[row.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("search"), {"keyword": "measurement"}), "release-85")
        self.assertNotContains(self.client.get(reverse("search_live_data_objects")), "release-85")
        self.assertNotContains(owner.get(reverse("search_live_data_objects")), "release-85")
        # A stale submit must not clear a subsequent deliberate private share.
        row.shared_users.add(self.reader)
        owner.post(endpoint, {**payload, "csrfmiddlewaretoken": token})
        self.assertEqual(self.client.get(download).status_code, 200)

    def test_removed_share_disappears_from_header_notifications_and_unread_count(self):
        self.assertContains(self.client.get(reverse("notification_list")), "restricted-17")
        owner_client = Client()
        owner_client.force_login(self.owner)
        owner_client.post(reverse("json_data_sharing", args=[self.record.pk]), {
            "action": "remove_user", "user_id": self.reader.pk,
        })
        page = self.client.get(reverse("notification_list"))
        self.assertNotContains(page, "restricted-17")
        self.assertEqual(page.context["unread_count"], 0)
        self.assertEqual(page.context["shared_data_count"], 0)
        self.assertNotContains(self.client.get(reverse("search")), "restricted-17")
        self.assertEqual(self.client.get(reverse("notification_open", args=[self.notice.pk])).status_code, 404)
        self.assertContains(owner_client.get(reverse("share")), "restricted-17")

    def test_pending_share_feedback_cannot_follow_a_browser_to_another_account(self):
        self.client.force_login(self.owner)
        url = reverse("json_data_sharing", args=[self.record.pk])
        result = self.client.post(url, {"action": "remove_user", "user_id": self.reader.pk})
        self.assertEqual(result.status_code, 302)
        self.assertNotIn("messages", result.cookies)
        self.client.post(reverse("home_logout"))
        self.client.force_login(self.reader)
        response = self.client.get(reverse("account_settings"))
        self.assertNotContains(response, "Removed sharing for")

    def test_only_live_grants_are_affected_by_mark_read(self):
        self.record.shared_users.clear()
        self.client.post(reverse("notification_mark_all_read"))
        self.notice.refresh_from_db()
        self.assertFalse(self.notice.is_read)

    def test_authenticated_pages_and_attachments_disallow_storage_by_http_caches(self):
        for name in ("json_data_detail", "json_data_export", "mechanical_csv_export", "object_knowledge_graph",
                     "search", "search_live_data_objects", "notification_list", "account_settings"):
            args = [self.record.pk] if name in {
                "json_data_detail", "json_data_export", "mechanical_csv_export", "object_knowledge_graph",
            } else []
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 200)
                directives = set(response.get("Cache-Control", "").lower().split(", "))
                self.assertTrue({"private", "no-store"} <= directives, directives)
                if response.streaming:
                    b"".join(response.streaming_content)

    def test_both_logout_urls_require_csrf_protected_post(self):
        for path in ("/logout/", "/accounts/logout/"):
            with self.subTest(path=path):
                client = Client(enforce_csrf_checks=True)
                client.force_login(self.reader)
                page = client.get(path)
                self.assertIn(SESSION_KEY, client.session)
                self.assertEqual(page.status_code, 200)
                self.assertEqual(client.post(path).status_code, 403)
                self.assertIn(SESSION_KEY, client.session)
                response = client.post(path, {"csrfmiddlewaretoken": client.cookies["csrftoken"].value})
                self.assertNotIn(SESSION_KEY, client.session)
                self.assertIn("no-store", response.headers.get("Cache-Control", ""))

    def test_removed_share_cannot_open_an_object_through_other_views(self):
        self.record.shared_users.clear()
        for name in ("json_data_detail", "json_data_export", "mechanical_csv_export", "object_knowledge_graph"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name, args=[self.record.pk]))
                self.assertEqual(response.status_code, 404)
                self.assertNotContains(response, "restricted-17", status_code=404)
        self.assertEqual(self.client.get(reverse("search"), {"keyword": "restricted"}).context["result_count"], 0)
