"""Confirm bounded, permission aware handling of bulk operations"""

import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import JSONData
from .object_hdf5 import decode_object


class BulkPrivacyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("lab")
        cls.other = User.objects.create_user("other")
        cls.owned = JSONData.objects.create(owner=cls.user, data={"identifier": "試験 Δ", "curve": [1.01, 2.0]})
        cls.second = JSONData.objects.create(owner=cls.user, data={"title": "Second"})
        cls.public = JSONData.objects.create(owner=cls.other, data={"title": "Public"}, access_type="all")
        cls.restricted = JSONData.objects.create(owner=cls.other, data={"title": "Revoked"})
        cls.restricted.shared_users.add(cls.user)

    def setUp(self):
        self.client.force_login(self.user)

    def selected(self, route, ids):
        return self.client.post(reverse(route), {"selected_objects": ids})

    def test_my_data_preserves_order_once_and_decodes_only_while_sending(self):
        ids = [self.second.pk, self.owned.pk, self.second.pk, self.public.pk, self.restricted.pk]
        with patch("apps.pages.object_storage.decode_object", wraps=decode_object) as read:
            response = self.selected("export_selected_my_data_objects", ids)
            self.assertEqual(read.call_count, 0)
            self.assertTrue(response.streaming)
            self.assertIn("no-store", response.headers["Cache-Control"])
            payload = json.loads(b"".join(response.streaming_content))
            self.assertEqual(read.call_count, 2)
        self.assertEqual(payload, [self.second.data, self.owned.data])

    def test_search_rechecks_live_grants_before_reading_each_object(self):
        ids = [self.public.pk, self.restricted.pk, self.owned.pk]
        response = self.selected("export_selected_search_results", ids)
        self.assertTrue(response.streaming)
        stream = iter(response.streaming_content)
        start = next(stream) + next(stream)
        self.restricted.shared_users.clear()
        with patch("apps.pages.object_storage.decode_object", wraps=decode_object) as read:
            data = json.loads(start + b"".join(stream))
            self.assertEqual(read.call_count, 1)
        self.assertEqual(data, [self.public.data, self.owned.data])

    def test_unavailable_search_selection_is_rejected_without_fetching_any_payload(self):
        self.restricted.shared_users.clear()
        with patch("apps.pages.object_storage.decode_object", side_effect=AssertionError("Unnecessary payload")):
            response = self.selected("export_selected_search_results", [self.owned.pk, self.restricted.pk])
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("Content-Disposition", response)

    def test_malformed_bulk_selections_cannot_delete_or_silently_change_the_request(self):
        for route in ("export_selected_my_data_objects", "export_selected_search_results",
                      "export_selected_my_data_csv", "export_selected_search_csv", "delete_selected_my_data_objects"):
            for bad in ("not-an-id", "9" * 100, "-1", "1_0", "", " 4"):
                with self.subTest(route=route, bad=bad):
                    response = self.selected(route, [self.owned.pk, bad])
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(JSONData.objects.filter(pk=self.owned.pk).exists())

    def test_upload_sized_selection_allows_csrf_and_form_fields_and_rejects_excess(self):
        url = reverse("export_selected_my_data_objects")
        form = {"selected_objects": [self.owned.pk] * 1000, "csrfmiddlewaretoken": "token"}
        response = self.client.post(url, form)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(b"".join(response.streaming_content)), [self.owned.data])
        form["selected_objects"].append(self.owned.pk)
        self.assertEqual(self.client.post(url, form).status_code, 302)

    def test_unicode_filename_uses_browser_compatible_attachment_header(self):
        response = self.client.get(reverse("json_data_export", args=[self.owned.pk]))
        self.assertIn("filename*=utf-8''", response["Content-Disposition"])
        self.assertEqual(response.json(), self.owned.data)
