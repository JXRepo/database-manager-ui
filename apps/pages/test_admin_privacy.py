"""Keep research data behind project permissions and protect account lifecycles"""

from django.contrib import admin
from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import AccountProfile, JSONData


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operator = User.objects.create_superuser("operator", "operator@example.org", "Local Synthetic 02!")
        cls.staff = User.objects.create_user("limited-staff", is_staff=True)
        cls.owner = User.objects.create_user("owner", password="Local Synthetic 92!")
        cls.obj = JSONData.objects.create(owner=cls.owner, data={"title": "Restricted experiment"})

    def test_generic_admin_forms_cannot_bypass_object_sharing_or_session_revocation(self):
        for model in admin.site._registry:
            self.assertNotEqual(model._meta.app_label, "pages")
        self.staff.user_permissions.add(*Permission.objects.filter(content_type__app_label="pages"))
        for operator in (self.staff, self.operator):
            self.client.force_login(operator)
            for path in (f"/admin/pages/jsondata/{self.obj.pk}/change/", "/admin/pages/uploadjob/",
                         "/admin/pages/accountprofile/", "/admin/pages/savedstudyanalysis/"):
                with self.subTest(path=path, user=operator.username):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 404)
                    self.assertNotContains(response, "Restricted experiment", status_code=404)
            self.assertEqual(self.client.get(reverse("json_data_export", args=[self.obj.pk])).status_code, 404)

    def test_admin_can_manage_users_without_external_fonts_or_research_data(self):
        self.assertNotContains(self.client.get("/admin/login/"), "fonts.googleapis.com")
        self.client.force_login(self.operator)
        response = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertContains(response, self.owner.username)
        self.assertNotContains(response, "fonts.googleapis.com")
        self.assertNotContains(response, "Restricted experiment")
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_staff_permissions_cannot_grant_control_over_account_credentials(self):
        self.staff.user_permissions.add(*Permission.objects.filter(
            content_type__app_label__in=("auth", "authtoken", "dyn_dt"),
        ))
        self.client.force_login(self.staff)
        for path in (reverse("admin:auth_user_changelist"), reverse("admin:auth_user_add"),
                     reverse("admin:auth_user_change", args=[self.owner.pk]),
                     reverse("admin:auth_user_password_change", args=[self.owner.pk]),
                     reverse("admin:auth_group_changelist")):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 403)
        self.assertFalse(any(model._meta.app_label in {"authtoken", "dyn_dt"} for model in admin.site._registry))

    def test_admin_cannot_cascade_account_deletion_to_another_owners_research(self):
        self.client.force_login(self.operator)
        response = self.client.post(reverse("admin:auth_user_delete", args=[self.owner.pk]), {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(JSONData.objects.filter(pk=self.obj.pk).exists())
        self.assertNotIn("delete_selected", admin.site._registry[User].get_actions(response.wsgi_request))

    def test_disabling_and_reenabling_an_account_cannot_restore_an_old_browser(self):
        browser = Client()
        browser.force_login(self.owner)
        self.client.force_login(self.operator)
        url = reverse("admin:auth_user_change", args=[self.owner.pk])
        fields = {"username": self.owner.username, "date_joined_0": "2026-10-10",
                  "date_joined_1": "12:00:00", "_save": "Save"}
        self.assertEqual(self.client.post(url, fields).status_code, 302)
        self.assertFalse(User.objects.get(pk=self.owner.pk).is_active)
        self.assertEqual(self.client.post(url, fields | {"is_active": "on"}).status_code, 302)
        self.assertTrue(User.objects.get(pk=self.owner.pk).is_active)
        self.assertEqual(browser.get(reverse("session_status")).json(), {"account": None})
        self.assertTrue(AccountProfile.objects.get(user=self.owner).session_revision > 0)

    @override_settings(PILOT_RATE_LIMITS={"password_login": {"limit": 1, "window_seconds": 900}})
    def test_admin_password_form_cannot_bypass_confirmation_limits(self):
        self.client.force_login(self.operator)
        data = {"old_password": "wrong"}
        self.assertEqual(self.client.post("/admin/password_change/", data).status_code, 200)
        result = self.client.post("/admin/password_change/", data)
        self.assertEqual(result.status_code, 429)
        self.assertIn("Retry-After", result)
