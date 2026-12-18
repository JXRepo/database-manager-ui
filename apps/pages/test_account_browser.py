"""Check account switching and active devices with real browser cookies"""

import json
import os
import shutil
import subprocess
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .models import AccountProfile, DataNotification, JSONData
from .browser_test_server import BrowserServerThread
from .upload_test_data import valid_upload_object


@override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"])
class AccountBrowserTests(StaticLiveServerTestCase):
    server_thread_class = BrowserServerThread

    def test_one_idle_tab_does_not_block_another_sessions_status_check(self):
        # Chrome can open a connection before it has a request to send.
        idle = HTTPConnection(self.host, self.server_thread.port, timeout=3)
        active = HTTPConnection(self.host, self.server_thread.port, timeout=3)
        try:
            idle.connect()
            active.request("GET", "/session/status/")
            response = active.getresponse()
            self.assertEqual(response.status, 200)
            self.assertJSONEqual(response.read(), {"account": None})
        finally:
            idle.close()
            active.close()

    def test_device_revocation_and_logout_across_tabs(self):
        self.assertTrue(shutil.which("node"))
        self.assertTrue(Path(os.environ.get("CHROMIUM_BIN", "/usr/bin/chromium")).is_file())
        user = User.objects.create_user(username="materials-browser", password="Local Synthetic Quartz 51!",
                                        email="synthetic@example.org")
        AccountProfile.objects.create(
            user=user, display_name="PrivateSynthetic" + "W" * 230, institution="M" * 255,
            getting_started_dismissed_at=timezone.now(),
        )
        JSONData.objects.bulk_create([
            JSONData(owner=user, data={"title": f"Page trial {number}"}) for number in range(102)
        ])
        public = JSONData.objects.create(owner=user, access_type="all", data={"title": "Test public data"})
        reader = User.objects.create_user(username="PrivateReader" + "W" * 130, email="hidden@example.org")
        pending = User.objects.create_user(username="orcid_0000000214512715")
        AccountProfile.objects.create(
            user=pending, authenticated_orcid="0000-0002-1451-2715", orcid_authenticated_at=timezone.now(),
        )
        self.client.force_login(pending)
        obj = JSONData.objects.create(owner=user, data={"title": "Synthetic private object"})
        obj.shared_users.add(reader)
        incoming = JSONData.objects.create(owner=reader, data={"title": "Shared volume " + "X" * 130,
                                                             "identifier": "shared-figure-" + "Z" * 130})
        incoming.shared_users.add(user)
        for record, actor, recipient in ((obj, user, reader), (incoming, reader, user)):
            DataNotification.objects.create(actor=actor, recipient=recipient, data_object=record,
                                            message=f"{actor.username} shared a simulation with you.")
        payload = [valid_upload_object(title=f"Private copper {i}", identifier=f"copper-{i}") for i in range(2)]
        with TemporaryDirectory(prefix="verification-mail-") as directory, override_settings(
            EMAIL_BACKEND="django.core.mail.backends.filebased.EmailBackend",
            EMAIL_FILE_PATH=directory, DEFAULT_FROM_EMAIL="Materials Platform <accounts@example.org>",
            PASSWORD_RESET_BASE_URL="", UPLOAD_INSTANCE_ID="",
        ):
            result = subprocess.run(
                [shutil.which("node"), str(settings.BASE_DIR / "tests/browser/session-control.cjs")],
                env=dict(os.environ, SESSION_TEST_URL=self.live_server_url, VERIFICATION_MAIL_DIR=directory,
                         SETUP_COOKIE_NAME=settings.SESSION_COOKIE_NAME,
                         SETUP_SESSION=self.client.cookies[settings.SESSION_COOKIE_NAME].value,
                         UPLOAD_SAMPLE=json.dumps(payload),
                         PUBLIC_PATH=reverse("json_data_detail", args=[public.pk]),
                         PRIVATE_PATH=reverse("json_data_detail", args=[obj.pk])),
                capture_output=True, text=True, timeout=100, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(AccountProfile.objects.get(user=user).recovery_email_digest)
        self.assertTrue(JSONData.objects.filter(pk=obj.pk).exists())
        self.assertTrue(JSONData.objects.filter(pk=public.pk, access_type="c").exists())
        uploaded = list(JSONData.objects.filter(owner=user, pk__gt=obj.pk).order_by("pk"))
        self.assertEqual([item.data for item in uploaded], payload)
        self.assertTrue(all(item.access_type == "c" and not item.shared_users.exists() for item in uploaded))
        print(result.stdout)
