"""Verify the inbox before creating either kind of research account"""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core import mail
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import AccountProfile
from .password_reset import recovery_email_digest
from .registration_test_helpers import TEST_EMAIL, TEST_MAIL, send_signup_code, verify_signup
from .test_orcid_auth import ORCIDCallbackTestMixin


@override_settings(**TEST_MAIL, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RegistrationVerificationTests(TestCase):
    def setUp(self):
        self.url = reverse("register")
        self.credentials = {
            "username": "trainee", "email": TEST_EMAIL,
            "password1": "Private&LocalTest557!", "password2": "Private&LocalTest557!",
        }

    def assert_no_account(self):
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertFalse(User.objects.exists())
        self.assertFalse(AccountProfile.objects.exists())

    def test_both_routes_require_verification_before_credentials_and_do_not_create_pending_users(self):
        for url in ("/register/", "/accounts/register/"):
            first = self.client.get(url)
            self.assertContains(first, "Send verification code")
            self.assertNotContains(first, 'name="password1"')
            self.assertNotContains(first, "optional")
            for data in (self.credentials, {**self.credentials, "action": "create", "verified": "1"}):
                result = self.client.post(url, data)
                self.assertEqual(result.status_code, 200)
                self.assertNotContains(result, self.credentials["password1"])
                self.assert_no_account()
        self.assertFalse(mail.outbox)

    def test_verified_signup_accepts_exact_password_and_allows_recovery_from_same_address(self):
        code = send_signup_code(self, self.client)
        page = self.client.get(self.url)
        self.assertContains(page, 'autocomplete="one-time-code"')
        self.assertNotContains(page, code)
        self.assertNotIn(code, str(dict(self.client.session)))
        self.assert_no_account()
        self.assertRedirects(self.client.post(self.url, {"action": "confirm", "code": code}), self.url)
        self.assert_no_account()
        page = self.client.get(self.url)
        self.assertContains(page, 'name="password1"')
        self.assertContains(page, 'data-credential-mode="register"')
        self.assertContains(page, TEST_EMAIL)
        old_key = self.client.session.session_key
        stale = Client()
        stale.cookies.update(self.client.cookies)
        self.assertRedirects(self.client.post("/register/", self.credentials), reverse("search"))
        self.assertFalse(Session.objects.filter(pk=old_key).exists())
        user = User.objects.get()
        self.assertTrue(user.check_password(self.credentials["password1"]))
        self.assertEqual(user.email, TEST_EMAIL)
        self.assertEqual(AccountProfile.objects.get(user=user).recovery_email_digest, recovery_email_digest(user))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        self.assertNotIn(TEST_EMAIL, str(dict(self.client.session)))
        self.assertNotIn(self.credentials["password1"], repr(dict(self.client.session)))
        stale.post(self.url, {**self.credentials, "username": "copy"})
        self.assertEqual(User.objects.count(), 1)
        visitor = Client()
        visitor.post(reverse("password_reset"), {"email": TEST_EMAIL})
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("/accounts/password-reset-confirm/", mail.outbox[-1].body)

    def test_other_browser_wrong_code_resend_expiry_and_address_switch_do_not_transfer_proof(self):
        with patch("secrets.randbelow", side_effect=[11112222, 33334444]):
            first = send_signup_code(self, self.client)
            second = send_signup_code(self, self.client)
        for browser, code in ((Client(), second), (self.client, first), (self.client, "１２３４５６７８")):
            browser.post(self.url, {"action": "confirm", "code": code})
            browser.post(self.url, self.credentials)
            self.assert_no_account()
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(minutes=11)):
            self.client.post(self.url, {"action": "confirm", "code": second})
            self.client.post(self.url, self.credentials)
            self.assert_no_account()

    def test_changed_address_or_expired_proof_requires_another_code(self):
        self.assertRedirects(verify_signup(self, self.client), self.url)
        result = self.client.post(self.url, {**self.credentials, "email": "elsewhere@example.org"})
        self.assertContains(result, "verified email")
        self.assert_no_account()
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(minutes=11)):
            self.client.post(self.url, self.credentials)
            self.assert_no_account()

    def test_a_long_verified_address_is_displayed_in_full_and_cannot_be_edited(self):
        email = "a" * 60 + "@" + "research." * 12 + "example.org"
        verify_signup(self, self.client, email)
        page = self.client.get(self.url)
        self.assertContains(page, f'<strong class="text-break">{email}</strong>', html=True)
        self.assertContains(page, 'type="hidden" name="email"')

    def test_restart_discards_proof_and_rejects_reuse_after_unrelated_login(self):
        verify_signup(self, self.client)
        self.assertRedirects(self.client.post(self.url, {"action": "restart"}), self.url)
        self.client.post(self.url, self.credentials)
        self.assert_no_account()
        verify_signup(self, self.client)
        someone = User.objects.create_user("existing")
        self.client.force_login(someone)
        self.assertRedirects(self.client.post(self.url, self.credentials), reverse("search"))
        self.assertNotIn(TEST_EMAIL, str(dict(self.client.session)))
        self.assertEqual(User.objects.count(), 1)

    def test_invalid_or_unavailable_address_does_not_send_or_store_a_code(self):
        for address in ("", "no domain", "a" * 250 + "@example.org"):
            self.client.post(self.url, {"action": "send", "email": address})
        with override_settings(DEFAULT_FROM_EMAIL=""):
            page = self.client.get(self.url)
            self.assertContains(page, "Registration is temporarily unavailable")
            self.assertNotContains(page, "Send verification code")
            self.client.post(self.url, {"action": "send", "email": TEST_EMAIL})
        with patch("django.core.mail.EmailMessage.send", side_effect=RuntimeError("private diagnostic")):
            page = self.client.post(self.url, {"action": "send", "email": TEST_EMAIL}, follow=True)
        self.assertContains(page, "could not send")
        self.assertNotContains(page, "private diagnostic")
        self.assertNotIn(TEST_EMAIL, str(dict(self.client.session)))
        self.assertFalse(mail.outbox)
        self.assert_no_account()

    def test_otp_issuance_and_attempts_are_bounded_and_require_csrf(self):
        post = {"action": "send", "email": TEST_EMAIL}
        protected = Client(enforce_csrf_checks=True)
        self.assertEqual(protected.post(self.url, post).status_code, 403)
        with patch("django.utils.timezone.now", return_value=timezone.now().replace(minute=5, second=0)):
            for _ in range(3):
                code = send_signup_code(self, self.client)
            denied = Client().post(self.url, {**post, "email": TEST_EMAIL.upper()}, REMOTE_ADDR="192.0.2.42")
            self.assertEqual(denied.status_code, 429)
            self.assertIn("Retry-After", denied)
            wrong = "1" * 8 if code != "1" * 8 else "0" * 8
            for _ in range(5):
                self.client.post(self.url, {"action": "confirm", "code": wrong})
            self.assertEqual(self.client.post(self.url, {"action": "confirm", "code": code}).status_code, 429)
        self.assertEqual(len(mail.outbox), 3)
        self.assert_no_account()

    def test_account_and_confirmation_commit_together_and_retry_after_invalid_credentials(self):
        verify_signup(self, self.client)
        page = self.client.post(self.url, {**self.credentials, "password2": "mismatch"})
        self.assertContains(page, "match")
        self.assert_no_account()
        with patch("apps.pages.models.AccountProfile.objects.create", side_effect=IntegrityError("details")):
            result = self.client.post(self.url, self.credentials)
            self.assertNotContains(result, "details")
        self.assert_no_account()
        self.assertRedirects(self.client.post(self.url, self.credentials), reverse("search"))


@override_settings(**TEST_MAIL, ORCID_CLIENT_ID="id", ORCID_CLIENT_SECRET="secret")
class ORCIDSignupVerificationTests(ORCIDCallbackTestMixin, TestCase):
    def begin(self):
        response = self._request_callback({"code": self.authorization_code})
        self.assertRedirects(response, reverse("register"))
        self.assertNotIn(self.access_token, str(dict(self.client.session)))
        self.assertNotIn(self.provider_email, str(dict(self.client.session)))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertFalse(User.objects.exists())
        self.assertFalse(AccountProfile.objects.exists())
        self.assertFalse(mail.outbox)

    def test_orcid_cannot_create_account_without_an_independent_inbox_challenge(self):
        self.begin()
        self.assertContains(self.client.get(reverse("register")), self.primary_orcid)
        result = verify_signup(self, self.client)
        self.assertRedirects(result, "/settings/orcid/setup/?next=%2Fsearch%2F")
        profile = AccountProfile.objects.get()
        self.assertEqual(profile.authenticated_orcid, self.primary_orcid)
        self.assertEqual(profile.user.email, TEST_EMAIL)
        self.assertEqual(profile.recovery_email_digest, recovery_email_digest(profile.user))
        self.assertFalse(profile.user.has_usable_password())
        self.assertNotIn(TEST_EMAIL, str(dict(self.client.session)))

    def test_stale_identity_cannot_link_itself_during_confirmation(self):
        self.begin()
        code = send_signup_code(self, self.client)
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(minutes=11)):
            self.client.post(reverse("register"), {"action": "confirm", "code": code})
            self.assertFalse(User.objects.exists())
            self.assertNotIn("_auth_user_id", self.client.session)

    def test_orcid_callback_cannot_replace_an_earlier_verified_credentials_form(self):
        verify_signup(self, self.client)
        mail.outbox.clear()
        self.begin()
        self.client.post(reverse("register"), {
            "username": "someone", "email": TEST_EMAIL,
            "password1": "LocalTest&Orchard557!", "password2": "LocalTest&Orchard557!",
        })
        self.assertFalse(User.objects.exists())
