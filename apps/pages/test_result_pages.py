"""Keep matching totals, access and selected rows consistent across result pages"""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import JSONData
from .views import _prepare_list_object


class ResultPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.viewer = User.objects.create_user(username="pageviewer")
        cls.owner = User.objects.create_user(username="otherlab")
        JSONData.objects.bulk_create([
            JSONData(owner=cls.viewer, access_type="all" if index % 2 == 0 else "c", data={
                "title": f"Sample {index}", "identifier": str(index), "software": "Test solver",
                "phase": [{"phase_name": "FCC", "elastic_model_name": "Isotropic", "grain_count": 60}], "creator": ["R. Smith"],
            }) for index in range(108)
        ])
        cls.hidden = JSONData.objects.create(owner=cls.owner, data={"title": "Sample hidden"})
        cls.visible = JSONData.objects.create(owner=cls.owner, data={"title": "Sample granted"})
        cls.visible.shared_users.add(cls.viewer)

    def setUp(self):
        self.client.force_login(self.viewer)

    def ids(self, response):
        return [row.pk for row in response.context["data_objects"]]

    def test_keyword_pages_keep_public_first_then_newest_and_never_repeat_hidden_data(self):
        url = reverse("search")
        query = {"keyword": "Sample", "advanced": "1"}
        first = self.client.get(url, query)
        second = self.client.get(url, {**query, "page": "2"})
        expected = list(JSONData.objects.exclude(pk=self.hidden.pk)
                        .order_by("access_type", "-uploaded_at", "-pk").values_list("pk", flat=True))
        self.assertEqual(len(self.ids(first)), 100)
        self.assertEqual(len(self.ids(second)), 9)
        self.assertEqual(first.context["result_count"], 109)
        self.assertEqual(self.ids(first) + self.ids(second), expected)
        self.assertNotContains(second, "Sample hidden")
        self.assertContains(first, "Select this page")
        self.assertContains(first, "keyword=Sample&amp;advanced=1&amp;page=2")
        self.assertContains(second, "Page 2 of 2")
        self.visible.shared_users.clear()
        later = self.client.get(url, query)
        self.assertEqual(later.context["result_count"], 108)
        self.assertNotIn(self.visible.pk, self.ids(later))

    def test_access_only_page_reads_just_the_requested_rows_and_malformed_pages_are_safe(self):
        url = reverse("search")
        with patch("apps.pages.views._prepare_list_object", wraps=_prepare_list_object) as prepare:
            page = self.client.get(url, {"access": "my_data", "page": 2})
            self.assertEqual(prepare.call_count, 8)
            self.assertEqual(len(self.ids(page)), 8)
        for page in ("-10", "0", "bogus", "9" * 250):
            with self.subTest(page=page):
                result = self.client.get(url, {"access": "my_data", "page": page, "per_page": 50000})
                self.assertEqual(len(self.ids(result)), 100)
        self.assertEqual(len(self.ids(self.client.get(url, {"access": "my_data", "per_page": 1000}))), 108)

    def test_my_data_preserves_filter_counts_page_boundaries_and_newest_order(self):
        url = reverse("json_data_list")
        query = {"creator": "R. Smith", "phase": "FCC"}
        first = self.client.get(url, query)
        second = self.client.get(url, {**query, "page": 2})
        self.assertEqual(len(self.ids(first)), 100)
        self.assertEqual(len(self.ids(second)), 8)
        self.assertEqual(self.ids(first) + self.ids(second),
                         list(JSONData.objects.filter(owner=self.viewer).order_by("-uploaded_at", "-pk")
                              .values_list("pk", flat=True)))
        self.assertContains(second, "108 of 108 data objects")
        self.assertContains(second, "Test solver (108)")
        self.assertContains(second, "creator=R.+Smith&amp;phase=FCC&amp;page=1")
        self.assertContains(second, 'name="selected_objects"', count=8)
        self.assertContains(first, "Select this page")
        self.assertNotContains(first, "Sample granted")
        small = self.client.get(url, {"access": "private", "page": 3}, follow=True)
        self.assertEqual(len(self.ids(small)), 54)
        self.assertNotContains(small, "Page 1 of 1")
        self.assertContains(small, "Select all")

    def test_preserve_repeated_conditions_and_only_offer_combined_page_within_limit(self):
        query = {
            "condition_field": ["elastic_model_name", "grain_count"], "condition_operator": ["words", "gt"],
            "condition_value": ["Isotropic", "50"],
        }
        page = self.client.get(reverse("search"), query)
        self.assertEqual(page.context["result_count"], 108)
        self.assertContains(page, "condition_value=Isotropic&amp;condition_value=50")
        self.assertContains(page, "per_page=1000")
        self.assertEqual(len(self.ids(page)), 100)
