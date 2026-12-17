"""Verify asynchronous recovery without sending external messages"""

import json
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.db import DatabaseError, connection, connections
from django.test import Client, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from .models import AccountProfile, RecoveryDispatch, UploadWorkerInstance
from .password_reset import confirmation_fields, recovery_lookup
from .recovery_dispatch import deliver_next, run_recovery_worker
from .registration_test_helpers import TEST_MAIL, TEST_EMAIL, verify_signup


INSTANCE = str(uuid.uuid4())


@override_settings(**TEST_MAIL, UPLOAD_INSTANCE_ID=INSTANCE,
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RecoveryDispatchTests(TransactionTestCase):
    """The real management command closes old database connections between jobs"""

    def setUp(self):
        verify_signup(self, self.client)
        signup = self.client.post(reverse("register"), {
            "email": TEST_EMAIL, "username": "dispatch-owner",
            "password1": "Private&LocalTest557!", "password2": "Private&LocalTest557!",
        })
        self.assertEqual(signup.status_code, 302)
        self.user = User.objects.get()
        self.worker = UploadWorkerInstance.objects.create(pk=INSTANCE, heartbeat_at=timezone.now())
        self.path = reverse("password_reset")
        mail.outbox.clear()

    def request_reset(self, address=TEST_EMAIL):
        return Client().post(self.path, {"email": address}, follow=True)

    def test_request_path_never_looks_up_accounts_or_waits_for_a_provider(self):
        with patch("django.core.mail.EmailMessage.send", side_effect=AssertionError("inline delivery")), \
                CaptureQueriesContext(connection) as queries:
            known = self.request_reset(TEST_EMAIL.upper())
            unknown = self.request_reset("nobody@example.org")
        self.assertRedirects(known, reverse("password_reset_done"))
        self.assertEqual(known.content, unknown.content)
        sql = " ".join(query["sql"] for query in queries)
        self.assertNotIn("auth_user", sql)
        self.assertNotIn("pages_accountprofile", sql)
        self.assertNotIn("example.org", sql.casefold())
        jobs = list(RecoveryDispatch.objects.values())
        self.assertEqual(len(jobs), 2)
        serialized = json.dumps(jobs, default=str)
        for text in (TEST_EMAIL, "example.org", self.user.username, self.user.password, "token"):
            self.assertNotIn(text, serialized)
        call_command("process_upload_jobs", once=True)
        call_command("process_upload_jobs", once=True)
        self.assertFalse(RecoveryDispatch.objects.exists())
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [TEST_EMAIL])
        url = re.search(r"https://materials\.example\.org(/accounts/password-reset-confirm/\S+)", message.body)
        self.assertIsNotNone(url)
        self.assertTrue(Client().get(url[1], follow=True).context["validlink"])

    def test_expired_request_and_revoked_confirmation_never_send(self):
        self.request_reset()
        self.assertFalse(mail.outbox)
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(minutes=11)):
            call_command("process_upload_jobs", once=True)
        self.assertFalse(mail.outbox)
        UploadWorkerInstance.objects.update_or_create(pk=INSTANCE, defaults={"heartbeat_at": timezone.now()})
        self.request_reset()
        AccountProfile.objects.filter(user=self.user).update(recovery_email_digest="")
        call_command("process_upload_jobs", once=True)
        self.assertFalse(mail.outbox)

    def test_delivery_rechecks_account_status_and_does_not_follow_address_changes(self):
        for changes in ({"email": "new@example.org"}, {"is_active": False}, {"password": "!disabled"}):
            with self.subTest(field=next(iter(changes))):
                UploadWorkerInstance.objects.update_or_create(pk=INSTANCE, defaults={"heartbeat_at": timezone.now()})
                self.request_reset()
                self.assertFalse(mail.outbox)
                User.objects.filter(pk=self.user.pk).update(**changes)
                call_command("process_upload_jobs", once=True)
                self.assertFalse(mail.outbox)
                self.user.save(update_fields=list(changes))

    def test_unknown_address_cannot_receive_an_older_request_after_registration(self):
        future_email = "later@example.org"
        self.request_reset(future_email)
        other = Client()
        verify_signup(self, other, future_email)
        credentials = {
            "email": future_email, "username": "later-account",
            "password1": "Private&LocalTest557!", "password2": "Private&LocalTest557!",
        }
        self.assertEqual(other.post(reverse("register"), credentials).status_code, 302)
        mail.outbox.clear()
        call_command("process_upload_jobs", once=True)
        self.assertFalse(mail.outbox)

    def test_unavailable_worker_or_failed_queue_write_returns_safe_feedback(self):
        self.worker.delete()
        for address in (TEST_EMAIL, "other@example.org"):
            self.assertContains(self.request_reset(address), "temporarily unavailable", status_code=503)
        self.assertNotContains(Client().get(reverse("register")), "Registration is temporarily unavailable")
        UploadWorkerInstance.objects.create(pk=INSTANCE, heartbeat_at=timezone.now())
        with patch("apps.pages.models.RecoveryDispatch.objects.create", side_effect=DatabaseError("private")):
            page = self.request_reset()
        self.assertContains(page, "temporarily unavailable", status_code=503)
        self.assertNotContains(page, "private", status_code=503)
        self.assertFalse(mail.outbox)

    def test_failed_delivery_has_no_diagnostic_or_address_and_does_not_retry(self):
        self.request_reset()
        self.assertFalse(mail.outbox)
        with patch("django.core.mail.EmailMessage.send", side_effect=RuntimeError("private diagnostic")) as send, \
                self.assertLogs("django.contrib.auth", level="ERROR") as logs:
            call_command("process_upload_jobs", once=True)
            call_command("process_upload_jobs", once=True)
        send.assert_called_once()
        captured = " ".join(logs.output)
        self.assertNotIn(TEST_EMAIL, captured)
        self.assertNotIn("private diagnostic", captured)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend")
    def test_expired_requests_are_cleaned_even_when_mail_is_disabled(self):
        requests = RecoveryDispatch.objects
        old = requests.create(destination=recovery_lookup(TEST_EMAIL))
        requests.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(minutes=11))
        recent = requests.create(destination=recovery_lookup(TEST_EMAIL))
        call_command("process_upload_jobs", once=True)
        self.assertEqual(list(requests.values_list("pk", flat=True)), [recent.pk])
        self.assertFalse(mail.outbox)


@override_settings(**TEST_MAIL, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RecoveryWorkerTests(TransactionTestCase):
    def setUp(self):
        user = User.objects.create_user("worker-recipient", email=TEST_EMAIL, password="Secret567!")
        AccountProfile.objects.create(user=user, **confirmation_fields(user))
        RecoveryDispatch.objects.create(destination=recovery_lookup(TEST_EMAIL))

    def test_worker_stops_after_delivery_and_closes_its_connection(self):
        stopping = threading.Event()
        delivered = threading.Event()
        send = mail.EmailMessage.send

        def capture(message, *args, **kwargs):
            sent = send(message, *args, **kwargs)
            delivered.set()
            return sent

        with patch("django.core.mail.EmailMessage.send", capture), ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(run_recovery_worker, stopping)
            try:
                self.assertTrue(delivered.wait(10))
            finally:
                stopping.set()
            worker.result(timeout=10)
            # Django intentionally ignores close() on an in memory database.
            if connection.vendor != "sqlite" or not connection.is_in_memory_db():
                self.assertIsNone(pool.submit(lambda: connection.connection).result(timeout=10))
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(RecoveryDispatch.objects.exists())

    @skipUnlessDBFeature("has_select_for_update_skip_locked")
    def test_simultaneous_workers_claim_each_request_only_once(self):
        ready = threading.Barrier(2)

        def claim():
            try:
                ready.wait(timeout=10)
                return deliver_next()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim) for _ in range(2)]
            self.assertCountEqual([future.result(timeout=10) for future in futures], [True, False])
        self.assertEqual([message.to for message in mail.outbox], [[TEST_EMAIL]])
        self.assertFalse(RecoveryDispatch.objects.exists())
