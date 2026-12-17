"""Complete the real email challenge using Django's in memory test inbox"""

import re

from django.core import mail
from django.test import override_settings
from django.urls import reverse


TEST_EMAIL = "researcher@example.org"
TEST_MAIL = {
    "DEBUG": True,
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    "DEFAULT_FROM_EMAIL": "Materials Platform <accounts@example.org>",
    "PASSWORD_RESET_BASE_URL": "https://materials.example.org",
}


def send_signup_code(test, client, email=TEST_EMAIL):
    """Submit an email only and retrieve the code from the test inbox"""
    with override_settings(**TEST_MAIL):
        count = len(mail.outbox)
        response = client.post(reverse("register"), {"action": "send", "email": email})
        test.assertRedirects(response, reverse("register"), fetch_redirect_response=False)
        test.assertEqual(len(mail.outbox), count + 1)
        message = mail.outbox[-1]
        test.assertEqual(message.to, [email])
        return re.search(r"\b\d{8}\b", message.body).group(0)


def verify_signup(test, client, email=TEST_EMAIL):
    """Complete inbox verification without using provider credentials"""
    code = send_signup_code(test, client, email)
    with override_settings(**TEST_MAIL):
        return client.post(reverse("register"), {"action": "confirm", "code": code})
