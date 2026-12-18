"""Exercise sensitive settings and login compatibility using local accounts"""

from unittest.mock import patch

from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import User
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import Resolver404, resolve, reverse

from .registration_test_helpers import TEST_EMAIL, verify_signup

from .models import AccountProfile


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountProtectionTests(TestCase):
    password = "  Cedar River 725! "
    new_password = "  Mint Branch 855! "

    def test_login_shows_field_errors_instead_of_redisplaying_an_empty_form(self):
        response = Client().post(reverse("login"), {"username": "x" * 155, "password": "unrelated"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "150 characters")
        self.assertNotContains(response, "unrelated")

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("lab", "lab@example.org", cls.password)
        cls.profile = AccountProfile.objects.create(user=cls.user, institution="Original")

    def setUp(self):
        self.client.force_login(self.user)
        self.fields = {"username": "lab", "email": "lab@example.org", "institution": "New"}

    def test_changing_or_clearing_recovery_email_or_renaming_requires_password(self):
        for changed in ({"email": "other@example.org"}, {"email": ""}, {"username": "renamed"}):
            with self.subTest(changed=changed):
                response = self.client.post(reverse("account_settings"), self.fields | changed)
                self.assertEqual(response.status_code, 200)
                self.assertIn("current_password", response.context["form"].errors)
                self.assertEqual(response.wsgi_request.user.username, "lab")
                self.assertEqual(response.wsgi_request.user.email, "lab@example.org")
                self.profile.refresh_from_db()
                self.user.refresh_from_db()
                self.assertEqual(self.user.email, "lab@example.org")
                self.assertEqual(self.user.username, "lab")
                self.assertEqual(self.profile.institution, "Original")

    def test_exact_password_required_and_never_redisplayed(self):
        data = self.fields | {"email": "changed@example.org", "current_password": self.password.strip()}
        response = self.client.post(reverse("account_settings"), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("current_password", response.context["form"].errors)
        self.assertNotContains(response, self.password.strip())
        self.assertContains(response, 'autocomplete="current-password"')
        response = self.client.post(reverse("account_settings"), data | {"current_password": self.password})
        self.assertRedirects(response, reverse("account_settings"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "changed@example.org")

    def test_password_change_does_not_restore_stale_account_fields(self):
        def update_email(*args, **kwargs):
            User.objects.filter(pk=self.user.pk).update(email="just-changed@example.org")

        with patch("apps.pages.auth_views.password_limit_response", side_effect=update_email):
            response = self.client.post(reverse("password_change"), {
                "old_password": self.password, "new_password1": "CurrentCopper%835Rain",
                "new_password2": "CurrentCopper%835Rain",
            })
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("CurrentCopper%835Rain"))
        self.assertEqual(self.user.email, "just-changed@example.org")

    @override_settings(PILOT_RATE_LIMITS={"password_login": {"limit": 1, "window_seconds": 900}})
    def test_reauthentication_limit_uses_current_account_even_for_different_requested_names(self):
        data = self.fields | {"username": "first", "current_password": "wrong"}
        self.assertEqual(self.client.post(reverse("account_settings"), data).status_code, 200)
        result = self.client.post(reverse("account_settings"), data | {"username": "second"})
        self.assertEqual(result.status_code, 429)
        self.assertIn("Retry-After", result)
        self.assertRedirects(self.client.post(reverse("account_settings"), self.fields), reverse("account_settings"))

    def test_large_institution_cannot_cause_database_error_or_partial_save(self):
        response = self.client.post(reverse("account_settings"), self.fields | {"institution": "x" * 256})
        self.assertEqual(response.status_code, 200)
        self.assertIn("institution", response.context["form"].errors)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.institution, "Original")

    def test_valid_profile_edits_need_no_password(self):
        self.assertRedirects(self.client.post(reverse("account_settings"), self.fields), reverse("account_settings"))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.institution, "New")

    def test_registration_login_and_password_change_keep_whitespace(self):
        client = Client()
        verify_signup(self, client)
        data = {"email": TEST_EMAIL, "username": "NewResearcher", "password1": self.password, "password2": self.password}
        self.assertRedirects(client.post(reverse("register"), data), reverse("search"))
        user = User.objects.get(username="NewResearcher")
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.check_password(self.password.strip()))
        client.logout()
        login = {"username": user.username, "password": self.password}
        self.assertRedirects(client.post(reverse("login"), login), reverse("search"))
        result = client.post(reverse("password_change"), {
            "old_password": self.password, "new_password1": self.new_password, "new_password2": self.new_password,
        })
        self.assertRedirects(result, reverse("password_change_done"))
        client.logout()
        login["password"] = self.new_password
        self.assertRedirects(client.post("/accounts/login/", login), reverse("search"))

    def test_unicode_username_normalization_matches_django_login(self):
        login = {"username": "ｌａｂ", "password": self.password}
        self.assertRedirects(Client().post(reverse("login"), login), reverse("search"))

    @override_settings(PILOT_RATE_LIMITS={"password_login": {"limit": 1, "window_seconds": 900}})
    def test_password_change_aliases_share_the_limit_and_keep_long_passwords(self):
        long_password = " Seventeen moons 4! " * 4
        data = {"old_password": self.password, "new_password1": long_password, "new_password2": long_password}
        response = self.client.post("/accounts/password-change/", data)
        self.assertRedirects(response, reverse("password_change_done"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(long_password))
        denied = self.client.post("/password/change/", data | {"old_password": long_password})
        self.assertEqual(denied.status_code, 429)

    def test_unrelated_theme_demo_pages_are_not_published(self):
        for path in ("/color/", "/typography/", "/feather-icon/", "/sample-page/"):
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)

    def expire_login_proof(self):
        session = self.client.session
        session.pop("login_authenticated_at", None)
        session.save()

    def test_old_login_cannot_attach_orcid_without_fresh_proof(self):
        self.expire_login_proof()
        result = self.client.get(reverse("orcid_connect"))
        self.assertEqual(result.status_code, 200)
        self.assertContains(result, "Current password")
        self.assertTemplateUsed(result, "accounts/account_base.html")
        self.assertNotIn("orcid_oauth_transaction", self.client.session)
        rejected = self.client.post("/settings/orcid/confirm/", {"current_password": "wrong"})
        self.assertContains(rejected, 'aria-describedby="current-password-error"')
        self.assertContains(rejected, 'id="current-password-error"')
        self.assertNotContains(rejected, 'value="wrong"')
        self.assertNotIn("login_authenticated_at", self.client.session)
        result = self.client.post("/settings/orcid/confirm/", {"current_password": self.password})
        self.assertRedirects(result, reverse("orcid_connect"), fetch_redirect_response=False)
        self.assertIn("login_authenticated_at", self.client.session)

    def test_old_login_cannot_remove_orcid_without_fresh_proof(self):
        self.profile.authenticated_orcid = "0000-0002-1825-0097"
        self.profile.save()
        self.expire_login_proof()
        data = {"orcid": self.profile.authenticated_orcid}
        url = reverse("orcid_disconnect")
        for password in ("", "wrong"):
            response = self.client.post(url, data | {"current_password": password})
            self.assertContains(response, "Current password")
            self.profile.refresh_from_db()
            self.assertEqual(self.profile.authenticated_orcid, data["orcid"])
        self.assertRedirects(self.client.post(url, data | {"current_password": self.password}),
                             reverse("account_settings"))
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.authenticated_orcid)

    def test_registration_and_settings_cope_with_concurrent_username_claims(self):
        data = {"email": TEST_EMAIL, "username": "newname", "password1": self.password, "password2": self.password}
        client = Client()
        verify_signup(self, client)
        with patch("apps.pages.registration.SignUpForm.save", side_effect=IntegrityError("collision")):
            response = client.post(reverse("register"), data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.assertNotIn(SESSION_KEY, client.session)
        with patch("apps.pages.views.AccountSettingsForm.save", side_effect=IntegrityError("collision")):
            response = self.client.post(reverse("account_settings"), self.fields | {
                "username": "newname", "current_password": self.password,
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.institution, "Original")
