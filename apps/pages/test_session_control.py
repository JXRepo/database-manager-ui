"""Verify independent device sessions and account specific revocation"""

from datetime import timedelta

from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import JSONData


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DeviceSessionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("device-researcher", password="Local test phrase 7")
        cls.unrelated = User.objects.create_user("another-lab")
        cls.record = JSONData.objects.create(owner=cls.user, data={"title": "Private series"})

    def sign_in(self, client):
        response = client.post(reverse("login"), {
            "username": self.user.username, "password": "Local test phrase 7", "remember_me": "on",
        })
        self.assertEqual(response.status_code, 302)

    def test_end_other_sessions_rejects_writes_and_allows_future_logins(self):
        old = Client()
        unrelated = Client()
        unrelated.force_login(self.unrelated)
        self.sign_in(old)
        self.sign_in(self.client)
        url = reverse("json_data_export", args=[self.record.pk])
        self.assertEqual(old.get(url).status_code, 200)
        current_key = self.client.session.session_key
        current_expiry = self.client.session["login_expires_at"]
        result = self.client.post("/settings/sign-out-others/")
        self.assertRedirects(result, reverse("account_settings"))
        self.assertNotEqual(self.client.session.session_key, current_key)
        self.assertEqual(self.client.session["login_expires_at"], current_expiry)
        self.assertEqual(self.client.get(url).status_code, 200)
        rejected = old.post(reverse("json_data_delete", args=[self.record.pk]))
        self.assertEqual(rejected.status_code, 302)
        self.assertNotIn(SESSION_KEY, old.session)
        self.assertTrue(JSONData.objects.filter(pk=self.record.pk).exists())
        self.assertEqual(unrelated.get(reverse("search")).status_code, 200)
        self.sign_in(old)
        self.assertEqual(old.get(url).status_code, 200)

    def test_stale_session_without_version_cannot_recover_after_revocation(self):
        old = Client()
        old.force_login(self.user)
        session = old.session
        for key in list(session.keys()):
            if not key.startswith("_auth"):
                del session[key]
        session.save()
        self.sign_in(self.client)
        self.client.post("/settings/sign-out-others/")
        self.assertEqual(old.get(reverse("search")).status_code, 302)
        self.assertNotIn(SESSION_KEY, old.session)

    def test_signing_out_other_sessions_preserves_current_temporary_selection(self):
        self.sign_in(self.client)
        selection = self.client.post(reverse("graph_selection_create"), {"selected_objects": [self.record.pk]})
        self.assertEqual(self.client.get(selection.url).status_code, 200)
        self.assertEqual(self.client.post("/settings/sign-out-others/").status_code, 302)
        self.assertEqual(self.client.get(selection.url).status_code, 200)

    def test_only_authenticated_csrf_protected_post_can_sign_out_other_devices(self):
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.user)
        self.client.force_login(self.user)
        endpoint = "/settings/sign-out-others/"
        self.assertEqual(guarded.get(endpoint).status_code, 405)
        self.assertEqual(guarded.post(endpoint).status_code, 403)
        self.assertEqual(Client().post(endpoint).status_code, 302)
        self.assertEqual(self.client.get(reverse("search")).status_code, 200)
        settings_page = guarded.get(reverse("account_settings"))
        self.assertContains(settings_page, endpoint)
        guarded.post(endpoint, {"csrfmiddlewaretoken": guarded.cookies["csrftoken"].value})
        self.assertEqual(self.client.get(reverse("search")).status_code, 302)

    def test_session_status_follows_current_account_without_renewing_or_disclosing_keys(self):
        status = "/session/status/"
        signed_out = self.client.get(status)
        self.assertEqual(signed_out.status_code, 200)
        self.assertEqual(signed_out.json(), {"account": None})
        self.sign_in(self.client)
        session = self.client.session
        session["login_expires_at"] = (timezone.now() + timedelta(days=2)).timestamp()
        session.save()
        now = self.client.get(status)
        self.assertEqual(now.json(), {"account": str(self.user.pk)})
        self.assertIn("no-store", now.headers["Cache-Control"])
        self.assertEqual(self.client.session["login_expires_at"], session["login_expires_at"])
        self.assertNotContains(now, session.session_key)
        other = Client()
        other.force_login(self.user)
        other.post("/settings/sign-out-others/")
        self.assertEqual(self.client.get(status).json(), {"account": None})

    def test_staff_credentials_always_use_short_browser_sessions(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.sign_in(self.client)
        session = self.client.session
        self.assertTrue(session.get_expire_at_browser_close())
        self.assertFalse(session.get("login_remember_me"))
        self.assertLessEqual(session["login_expires_at"], (timezone.now() + timedelta(hours=8)).timestamp())

    def test_dashboard_and_signed_out_landing_share_the_tab_guard(self):
        self.sign_in(self.client)
        settings = self.client.get(reverse("account_settings"))
        self.assertContains(settings, "assets/js/session-guard.js", count=1)
        self.assertContains(settings, f'data-account="{self.user.pk}"')
        self.assertContains(settings, 'data-status="/session/status/"')
        self.assertNotContains(settings, self.client.session.session_key)
        landing = self.client.post(reverse("home_logout"), follow=True)
        self.assertContains(landing, "assets/js/session-guard.js", count=1)
        self.assertContains(landing, 'data-account=""')
