"""Check active page resources and inline script restrictions"""

import re
from html.parser import HTMLParser

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from .models import JSONData


class ActiveResources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.remote = []
        self.inline = []
        self.handlers = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"link", "script", "iframe", "img"}:
            url = values.get("href") or values.get("src") or ""
            if url.startswith(("//", "https:", "http:")):
                self.remote.append(url)
        if tag == "script" and "src" not in values and values.get("type") != "application/json":
            self.inline.append(values.get("nonce"))
        self.handlers.extend(name for name in values if name.startswith("on"))


class BrowserPolicyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("lab")
        cls.record = JSONData.objects.create(owner=cls.user, data={"title": "Synthetic results"})

    def assert_page_policy(self, response):
        self.assertEqual(response.status_code, 200)
        page = ActiveResources()
        page.feed(response.content.decode())
        self.assertEqual(page.remote, [])
        self.assertEqual(page.handlers, [])
        policy = response.headers["Content-Security-Policy"]
        script = re.search(r"script-src 'self' 'nonce-([\w-]+)'", policy)
        self.assertIsNotNone(script)
        self.assertGreaterEqual(len(script[1]), 24)
        self.assertTrue(all(nonce == script[1] for nonce in page.inline))
        self.assertIn("object-src 'none'", policy)
        self.assertIn("base-uri 'none'", policy)
        self.assertNotIn("'unsafe-eval'", policy)
        framing = "'self'" if response["X-Frame-Options"] == "SAMEORIGIN" else "'none'"
        self.assertIn("frame-ancestors " + framing, policy)
        return script[1]

    def test_application_scripts_are_local_and_each_page_uses_a_fresh_nonce(self):
        seen = set()
        for name in ("index", "login", "register", "password_reset"):
            with self.subTest(page=name):
                nonce = self.assert_page_policy(self.client.get(reverse(name)))
                self.assertNotIn(nonce, seen)
                seen.add(nonce)
        self.client.force_login(self.user)
        for name in ("search", "account_settings", "notification_list", "json_data_list", "json_data_detail",
                     "password_change", "upload_json", "charts", "index", "search"):
            with self.subTest(page=name):
                url = reverse(name, args=[self.record.pk] if name == "json_data_detail" else [])
                nonce = self.assert_page_policy(self.client.get(url))
                self.assertNotIn(nonce, seen)
                seen.add(nonce)

    def test_private_detail_needs_no_external_library_downloads(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("json_data_detail", args=[self.record.pk]))
        for path in ("vendor/chart.js/chart.umd.min.js", "vendor/three/three.module.min.js",
                     "vendor/three/OrbitControls.js", "vendor/open-sans/index.css"):
            with self.subTest(asset=path):
                self.assertTrue(finders.find(path))
                self.assertContains(response, path)
        self.assertNotContains(response, "cdn.jsdelivr.net")
        self.assertNotContains(response, "Django Datta Able")
        self.assertNotContains(response, "app-generator.dev")
