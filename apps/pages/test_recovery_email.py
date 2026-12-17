"""Verify inbox ownership from the signed in account without exposing a code"""

import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import AccountProfile


@override_settings(
    DEBUG=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="Materials Platform <accounts@example.org>",
    PASSWORD_RESET_BASE_URL="https://materials.example.org",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class RecoveryEmailTests(TestCase):
    def setUp(self):
        self.password = "LocalTest&Orchard557!"
        self.user = User.objects.create_user("researcher", "sample@example.org", self.password)
        self.client.force_login(self.user)
        self.path = "/settings/recovery-email/"
        self.settings_url = reverse("account_settings")

    def send_code(self):
        count = len(mail.outbox)
        response = self.client.post(self.path, {"action": "send"}, follow=True)
        self.assertRedirects(response, self.settings_url)
        self.assertEqual(len(mail.outbox), count + 1)
        message = mail.outbox[-1]
        self.assertEqual(message.to, [self.user.email])
        self.assertNotIn(self.user.username, message.body)
        code = re.search(r"\b\d{8}\b", message.body).group(0)
        self.assertNotContains(response, code)
        self.assertNotIn(code, str(dict(self.client.session)))
        self.assertContains(response, 'autocomplete="one-time-code"')
        return code

    def confirm(self, code, client=None):
        return (client or self.client).post(self.path, {"action": "confirm", "code": code}, follow=True)

    def test_strict_mode_requires_confirmation_for_reset_mail_and_existing_tokens(self):
        visitor = Client()
        data = {"email": self.user.email}
        token_path = reverse("password_reset_confirm", args=[
            urlsafe_base64_encode(force_bytes(self.user.pk)), default_token_generator.make_token(self.user),
        ])
        self.assertRedirects(visitor.post(reverse("password_reset"), data), reverse("password_reset_done"))
        self.assertEqual(mail.outbox, [])
        self.assertFalse(visitor.get(token_path, follow=True).context["validlink"])
        response = self.confirm(self.send_code())
        self.assertContains(response, "Recovery email verified")
        self.assertTrue(AccountProfile.objects.get(user=self.user).recovery_email_digest)
        self.assertRedirects(visitor.post(reverse("password_reset"), data), reverse("password_reset_done"))
        self.assertIn("/accounts/password-reset-confirm/", mail.outbox[-1].body)
        self.assertEqual(len(mail.outbox), 2)

    def test_confirmation_is_bound_to_the_account_browser_and_current_address(self):
        code = self.send_code()
        other = Client()
        other.force_login(self.user)
        self.assertNotContains(self.confirm(code, other), "Recovery email verified")
        self.assertNotContains(self.confirm("not a number"), "Recovery email verified")
        self.assertNotContains(self.confirm("１２３４５６７８"), "Recovery email verified")
        User.objects.filter(pk=self.user.pk).update(email="different@example.org")
        self.assertNotContains(self.confirm(code), "Recovery email verified")
        self.assertFalse(AccountProfile.objects.get(user=self.user).recovery_email_digest)

    def test_edited_or_removed_address_invalidates_verification(self):
        self.confirm(self.send_code())
        self.assertContains(self.client.get(self.settings_url), "Recovery email verified")
        for changed in ("new@example.org", self.user.email, ""):
            response = self.client.post(self.settings_url, {
                "username": self.user.username, "email": changed, "current_password": self.password,
            }, follow=True)
            self.assertRedirects(response, self.settings_url)
            self.assertNotContains(response, "Recovery email verified")
            self.assertFalse(AccountProfile.objects.get(user=self.user).recovery_email_digest)

    def test_expired_replaced_and_incorrect_codes_do_not_verify_an_email(self):
        with patch("secrets.randbelow", side_effect=[1234567, 98765432]):
            first = self.send_code()
            self.assertEqual(first, "01234567")
            second = self.send_code()
        self.assertNotContains(self.confirm(first), "Recovery email verified")
        later = timezone.now() + timedelta(minutes=11)
        with patch("django.utils.timezone.now", return_value=later):
            self.assertNotContains(self.confirm(second), "Recovery email verified")
        self.assertFalse(AccountProfile.objects.get(user=self.user).recovery_email_digest)

    def test_sending_and_confirming_are_limited_separately_and_require_csrf(self):
        guest = Client()
        self.assertEqual(guest.post(self.path, {"action": "send"}).status_code, 302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.user)
        self.assertEqual(csrf.post(self.path, {"action": "send"}).status_code, 403)
        self.assertEqual(self.client.get(self.path).status_code, 405)
        fixed = timezone.now().replace(minute=5, second=0, microsecond=0)
        with patch("django.utils.timezone.now", return_value=fixed):
            for _ in range(3):
                code = self.send_code()
            self.assertEqual(self.client.post(self.path, {"action": "send"}).status_code, 429)
            wrong = "1" * 8 if code != "1" * 8 else "0" * 8
            for _ in range(5):
                self.assertEqual(self.confirm(wrong).status_code, 200)
            self.assertEqual(self.confirm(code).status_code, 429)
        self.assertEqual(len(mail.outbox), 3)
        self.assertFalse(AccountProfile.objects.get(user=self.user).recovery_email_digest)

    def test_missing_email_delivery_or_server_error_does_not_expose_mail_or_codes(self):
        with override_settings(DEFAULT_FROM_EMAIL=""):
            self.assertNotContains(self.client.get(self.settings_url), "Send verification code")
            self.assertContains(self.client.post(self.path, {"action": "send"}, follow=True), "unavailable")
        with patch("django.core.mail.EmailMessage.send", side_effect=RuntimeError("secret details")):
            response = self.client.post(self.path, {"action": "send"}, follow=True)
        self.assertContains(response, "could not send")
        self.assertNotContains(response, "secret details")
        self.assertNotContains(response, 'autocomplete="one-time-code"')
        self.assertEqual(mail.outbox, [])

    def test_existing_unverified_account_keeps_login_but_receives_no_recovery_message(self):
        self.assertContains(self.client.get(self.settings_url), "Send verification code")
        visitor = Client()
        visitor.post(reverse("password_reset"), {"email": self.user.email})
        self.assertEqual(mail.outbox, [])
        self.assertTrue(visitor.login(username=self.user.username, password=self.password))
