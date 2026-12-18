"""Keep long sharing and notification lists bounded by live grants"""

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .context_processors import shared_data_notifications
from .models import DataNotification, JSONData


class ActivityPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="copper")
        cls.reader = User.objects.create_user(username="reader", email="hidden@example.org")
        cls.objects = JSONData.objects.bulk_create([
            JSONData(owner=cls.owner, data={"Title": f"Specimen {i}", "Identifier": f"batch-{i}"})
            for i in range(53)
        ])
        JSONData.shared_users.through.objects.bulk_create([
            JSONData.shared_users.through(jsondata_id=obj.pk, user_id=cls.reader.pk) for obj in cls.objects
        ])
        DataNotification.objects.bulk_create([
            DataNotification(actor=cls.owner, recipient=cls.reader, data_object=obj,
                             notification_type=DataNotification.TYPE_SHARED_DATA, message=f"Notification {i}",
                             is_read=i < 50)
            for i, obj in enumerate(cls.objects)
        ])

    def test_incoming_shares_page_with_real_titles_and_identifiers(self):
        self.client.force_login(self.reader)
        with patch("apps.pages.object_storage.decode_object", side_effect=AssertionError("Unneeded arrays")):
            first = self.client.get(reverse("share"))
            self.assertEqual(len(first.context["shared_with_me_objects"]), 50)
            self.assertContains(first, "Specimen 52")
            self.assertContains(first, "batch-52")
            self.assertNotContains(first, "Specimen 0<")
            page = self.client.get(reverse("share"), {"incoming": "2"})
            self.assertEqual(len(page.context["shared_with_me_objects"]), 3)
            self.assertContains(page, "Specimen 0")
        self.objects[0].shared_users.clear()
        stale = self.client.get(reverse("share"), {"incoming": "999"})
        self.assertNotContains(stale, "Specimen 0")

    def test_result_headings_distinguish_owner_grants_and_incoming_shares(self):
        """Report sharing on collapsed rows without revealing the recipients"""
        target = self.objects[0]
        self.client.force_login(self.owner)
        for route, params in (("search", {"access": "my_data"}), ("json_data_list", {})):
            response = self.client.get(reverse(route), params)
            self.assertContains(response, "Private · Shared", count=53)
            self.assertNotContains(response, self.reader.email)
            self.assertContains(response, " UTC</time>", count=53)
        self.client.force_login(self.reader)
        incoming = self.client.get(reverse("search"), {"access": "shared_with_me"})
        self.assertContains(incoming, "Shared with me</span>", count=53)
        self.assertNotContains(incoming, "Private · Shared")
        target.shared_users.clear()
        self.client.force_login(self.owner)
        current = self.client.get(reverse("search"), {"access": "my_data"})
        self.assertContains(current, "Private · Shared", count=52)
        self.assertContains(current, "Private</span>")

    def test_history_differentiates_a_past_event_from_a_current_grant(self):
        self.client.force_login(self.owner)
        self.objects[0].shared_users.clear()
        with CaptureQueriesContext(connection) as captured:
            history = self.client.get(reverse("share"), {"history": "2", "tab": "history"})
        for query in captured:
            if "object_labels" in query["sql"]:
                for field in ("first_name", "email", "password", "last_login", "source_json_digest"):
                    self.assertNotIn(f'"{field}"', query["sql"])
        self.assertEqual(len(history.context["share_events"]), 3)
        self.assertContains(history, "batch-0")
        self.assertContains(history, "No current grant")
        self.assertContains(history, "Shared now")
        self.assertNotContains(history, self.reader.email)
        self.assertContains(history, reverse("json_data_detail", args=[self.objects[0].pk]) + "#sharing")

    def test_header_reads_five_current_labels_and_the_real_unread_count_in_one_query(self):
        request = SimpleNamespace(user=self.reader)
        DataNotification.objects.update(is_read=False)
        self.objects[-1].shared_users.clear()
        with CaptureQueriesContext(connection) as captured:
            data = shared_data_notifications(request)
        self.assertEqual(len(captured), 1)
        for field in ('"password"', '"email"', '"hdf5_payload"'):
            self.assertNotIn(field, captured[0]["sql"])
        self.assertEqual(data["shared_data_count"], 52)
        self.assertEqual(len(data["shared_data_notifications"]), 5)
        self.assertEqual(data["shared_data_notifications"][0]["title"], "batch-51")
        DataNotification.objects.update(is_read=True)
        self.assertEqual(shared_data_notifications(request)["shared_data_count"], 0)

    def test_unread_filter_and_pages_recheck_access(self):
        self.client.force_login(self.reader)
        all_items = self.client.get(reverse("notification_list"))
        self.assertEqual(len(all_items.context["notifications"]), 50)
        self.assertEqual(all_items.context["unread_count"], 3)
        self.objects[-1].shared_users.clear()
        page = self.client.get(reverse("notification_list"), {"unread": "1", "page": "999"})
        self.assertEqual(len(page.context["notifications"]), 2)
        self.assertEqual(page.context["unread_count"], 2)
        self.assertNotContains(page, "batch-52")
        self.assertContains(page, "batch-51")
        self.assertNotContains(page, "Notification 42")
        self.client.post(reverse("notification_mark_all_read"))
        page = self.client.get(reverse("notification_list"), {"unread": "1"})
        self.assertContains(page, "No unread notifications")
        self.assertEqual(DataNotification.objects.filter(is_read=False).count(), 1)
