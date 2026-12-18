import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.pages.browser_test_server import BrowserServerThread
from apps.pages.models import AccountProfile, JSONData
from apps.pages.upload_test_data import valid_upload_object


@skipUnless(shutil.which("node") and Path(os.environ.get("CHROMIUM_BIN", "/usr/bin/chromium")).is_file(),
            "Charts browser checks require Node and Chromium")
@override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"])
class ChartsBrowserTests(StaticLiveServerTestCase):
    """
    Exercise real Charts navigation and desktop layout against isolated SQLite
    """

    server_thread_class = BrowserServerThread

    def test_desktop_statistics_navigation_and_progressive_enhancement(self):
        """
        Chart controls and drillthrough remain usable with long and empty data
        """
        viewer = User.objects.create_user(username="charts-browser-viewer")
        owner = User.objects.create_user(username="charts-browser-owner")
        empty = User.objects.create_user(username="charts-browser-empty")
        sparse = User.objects.create_user(username="charts-browser-sparse")
        diverse = User.objects.create_user(username="charts-browser-diverse")
        narrow = User.objects.create_user(username="charts-browser-narrow")
        paired = User.objects.create_user(username="charts-browser-paired")
        catalog = User.objects.create_user(username="charts-browser-catalog")
        for user in (viewer, empty, sparse, diverse, narrow, paired, catalog):
            AccountProfile.objects.create(user=user, getting_started_dismissed_at=timezone.now())
        JSONData.objects.bulk_create([
            JSONData(owner=catalog, access_type="c", data=valid_upload_object(
                identifier=f"catalog-{i:02d}", phase=[{"phase_name": f"Material {i:02d}"}],
                stress={"S11": [0, 1]}, total_strain={"E11": [0, .1]},
                mechanical_BC=[{"loading_type": f"Type {i:02d}", "loading_mode": "static"}],
                global_temperature=i, units={"Temperature": "F"},
            )) for i in range(55)
        ])
        for index in range(24):
            phase = ("Copper", "Nickel", "Steel")[index % 3]
            if index % 4 == 0:
                phase += " (synthetic reference)"
            data = valid_upload_object(
                identifier=f"charts-browser-{index}", title=f"{phase} simulation {index + 1}",
                software=f"Software {index % 12 + 1}", global_temperature=273 + index * 25,
                discretization_count=(index + 1) * 1024,
                phase=[{"phase_name": phase,
                        "constitutive_model": {"elastic_model_name": "Anisotropic elasticity",
                                               "plastic_model_name": "Crystal plasticity"},
                        "orientation": {"grain_count": (index + 1) * 10, "texture_type": "Goss"}}],
                mechanical_BC=[{"loading_type": "force", "loading_mode": "static" if index % 2 else "cyclic"}],
                plastic_strain={"equivalent_plastic_strain": [0, .005]} if index % 2 else {},
            )
            if index % 4 == 0:
                data["stress"] = {"stress_11": [0, 1]}
                data["total_strain"] = {"strain_33": [0, .01]}
            if index == 22:
                data.pop("global_temperature")
            if index in (8, 20):
                data["discretization_count"] = 10 ** 50 + (1 if index == 20 else 0)
                data["phase"][0]["orientation"]["grain_count"] = data["discretization_count"]
            JSONData.objects.create(owner=viewer, data=data, access_type="all" if index % 2 == 0 else "c")
            if index in (8, 20):
                JSONData.objects.create(owner=narrow, data=data, access_type="c")
        long_data = valid_upload_object(
            identifier="long-identifier-" * 25,
            title="A detailed simulation title with long metadata " * 15,
            phase=[{"phase_name": "Titanium with a very long descriptive phase name " * 12,
                    "constitutive_model": {"plastic_model_name": "No plasticity in this elastic reference"}}],
            software="A solver with a very long uploaded descriptive name " * 14,
            global_temperature=300,
        )
        JSONData.objects.create(owner=owner, data=long_data, access_type="all")
        shared = JSONData.objects.create(owner=owner, data=valid_upload_object(identifier="shared-record",
                                        phase=[{"phase_name": "Aluminium"}]), access_type="c")
        shared.shared_users.add(viewer)
        JSONData.objects.create(owner=owner, data=valid_upload_object(identifier="hidden-private-marker"), access_type="c")
        JSONData.objects.create(owner=sparse, data=valid_upload_object(
            identifier="optional-values-absent",
            phase=[{"phase_name": "Copper", "constitutive_model": {
                "elastic_parameters": {"E": 100},
                "plastic_model_name": "No plasticity in this elastic reference",
            }}],
        ), access_type="c")
        for index in range(8):
            wide_label = "W" * 40 if index % 2 == 0 else "材料模拟" * 20
            data = valid_upload_object(
                identifier=f"varied-charts-{index}", software=f"{index + 1} {wide_label}",
                phase=[{"phase_name": f"{index + 1} {wide_label} (synthetic reference)", "constitutive_model": {
                    "elastic_model_name": f"{index + 1} {wide_label}",
                    "plastic_model_name": "Crystal plasticity"},
                    "orientation": {"grain_count": (index + 1) * 100,
                                    "texture_type": f"{index + 1} {wide_label}"}}],
                global_temperature=300 + index * 25,
                mechanical_BC=[{"loading_type": f"{index % 7 + 1} {wide_label}",
                                "loading_mode": f"{index % 5 + 1} {wide_label}"}],
            )
            if index == 0:
                data["mechanical_BC"].extend([
                    {"loading_type": "force", "loading_mode": "cyclic"},
                    {"loading_type": "displacement", "loading_mode": "static"},
                    {"loading_type": "Force", "loading_mode": "CYCLIC"},
                ])
            JSONData.objects.create(owner=diverse, data=data, access_type="c")
            if index == 0:
                JSONData.objects.create(owner=paired, data=data, access_type="c")
        sample_path = settings.BASE_DIR / "example_json_files" / "a46fde6c.json"
        sample_source = None
        sample_object = None
        sample_cookie = None
        if sample_path.is_file():
            sample_source = sample_path.read_bytes()
            sample_user = User.objects.create_user(username="charts-browser-sample")
            AccountProfile.objects.create(user=sample_user, getting_started_dismissed_at=timezone.now())
            sample_object = JSONData.objects.create(owner=sample_user, data=json.loads(sample_source), access_type="c")
            sample_client = Client()
            sample_client.force_login(sample_user)
            sample_cookie = sample_client.cookies[settings.SESSION_COOKIE_NAME].value
        empty_client = Client()
        empty_client.force_login(empty)
        empty_cookie = empty_client.cookies[settings.SESSION_COOKIE_NAME].value
        sparse_client = Client()
        sparse_client.force_login(sparse)
        diverse_client = Client()
        diverse_client.force_login(diverse)
        narrow_client = Client()
        narrow_client.force_login(narrow)
        paired_client = Client()
        paired_client.force_login(paired)
        catalog_client = Client()
        catalog_client.force_login(catalog)
        self.client.force_login(viewer)
        environment = dict(os.environ, CHARTS_BASE_URL=self.live_server_url,
                           CHARTS_SESSION=self.client.cookies[settings.SESSION_COOKIE_NAME].value,
                           CHARTS_EMPTY_SESSION=empty_cookie, CHARTS_COOKIE_NAME=settings.SESSION_COOKIE_NAME,
                           CHARTS_SPARSE_SESSION=sparse_client.cookies[settings.SESSION_COOKIE_NAME].value,
                           CHARTS_DIVERSE_SESSION=diverse_client.cookies[settings.SESSION_COOKIE_NAME].value,
                           CHARTS_NARROW_SESSION=narrow_client.cookies[settings.SESSION_COOKIE_NAME].value,
                           CHARTS_CATALOG_SESSION=catalog_client.cookies[settings.SESSION_COOKIE_NAME].value,
                           CHARTS_PAIRED_SESSION=paired_client.cookies[settings.SESSION_COOKIE_NAME].value)
        if sample_cookie:
            environment.update(CHARTS_SAMPLE_SESSION=sample_cookie,
                               CHARTS_SAMPLE_DETAIL_URL=reverse("json_data_detail", args=[sample_object.pk]))
        result = subprocess.run([shutil.which("node"), str(settings.BASE_DIR / "tests/browser/charts.cjs")],
                                env=environment, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        if sample_source is not None:
            self.assertEqual(sample_path.read_bytes(), sample_source)
            sample_object.refresh_from_db()
            self.assertEqual(sample_object.data, json.loads(sample_source))
        print(result.stdout)
