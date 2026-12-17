import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core import checks
from django.test import SimpleTestCase, override_settings


class ProductionSettingsImportTests(SimpleTestCase):
    """
    Test production settings import behavior
    """

    @classmethod
    def setUpClass(cls):
        """
        Set shared paths for subprocess imports
        """
        super().setUpClass()
        cls.project_root = Path(__file__).resolve().parents[2]
        cls.import_script = textwrap.dedent(
            """
            import importlib
            import json

            import dotenv

            dotenv.load_dotenv = lambda *args, **kwargs: False
            settings = importlib.import_module("config.settings")
            print(
                json.dumps(
                    {
                        "allowed_hosts": settings.ALLOWED_HOSTS,
                        "csrf_trusted_origins": settings.CSRF_TRUSTED_ORIGINS,
                        "database": settings.DATABASES["default"],
                        "debug": settings.DEBUG,
                        "email_backend": settings.EMAIL_BACKEND,
                        "default_from_email": settings.DEFAULT_FROM_EMAIL,
                        "password_reset_base_url": settings.PASSWORD_RESET_BASE_URL,
                        "password_reset_timeout": settings.PASSWORD_RESET_TIMEOUT,
                        "orcid_base_url": settings.ORCID_BASE_URL,
                        "secret_key": settings.SECRET_KEY,
                        "trusted_proxy_hops": settings.TRUSTED_PROXY_HOPS,
                        "database_budget": settings.UPLOAD_DATABASE_CAPACITY_BYTES,
                        "attempts": settings.PILOT_RATE_LIMITS["upload"],
                        "upload_limits": [
                            settings.PILOT_MAX_UPLOAD_FILE_BYTES, settings.PILOT_MAX_UPLOAD_REQUEST_BYTES,
                            settings.PILOT_MAX_USER_JSON_BYTES, settings.UPLOAD_STAGING_MAX_BYTES,
                        ],
                    },
                    default=str,
                    sort_keys=True,
                )
            )
            """
        )

    def _import_settings(self, **overrides):
        """
        Import config.settings in a controlled subprocess
        """
        env = {}
        for key in ("PATH", "LANG", "LC_ALL", "TZ", "SYSTEMROOT"):
            value = os.environ.get(key)
            if value is not None:
                env[key] = value

        env["PYTHONPATH"] = str(self.project_root)
        for key, value in overrides.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
        return subprocess.run(
            [sys.executable, "-c", self.import_script],
            cwd=self.project_root,
            capture_output=True,
            text=True,
            env=env,
        )

    def test_storage_limits_can_be_set_without_code_changes(self):
        result = self._import_settings(
            DEBUG="True", UPLOAD_MAX_FILE_MIB="25", UPLOAD_MAX_REQUEST_MIB="75",
            UPLOAD_USER_QUOTA_MIB="300", UPLOAD_STAGING_BUDGET_MIB="200",
            UPLOAD_DATABASE_CAPACITY_BYTES="10000000000000",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["upload_limits"], [value * 1024**2 for value in (25, 75, 300, 200)])
        self.assertEqual(json.loads(result.stdout)["database_budget"], 10_000_000_000_000)

    def test_render_and_other_hosts_share_upload_defaults_and_honor_overrides(self):
        production = dict(
            DEBUG="False", SECRET_KEY="synthetic", DB_ENGINE="postgresql", DB_NAME="local",
            DB_USERNAME="local", DB_PASS="local", DB_HOST="db.example.org", DB_PORT="5432",
        )
        for overrides, expected in (
            ({}, (100, 250)),
            ({"RENDER_EXTERNAL_HOSTNAME": "pilot.example.org"}, (100, 250)),
            ({"RENDER_EXTERNAL_HOSTNAME": "pilot.example.org", "UPLOAD_MAX_FILE_MIB": "80"}, (80, 250)),
            ({"RENDER_EXTERNAL_HOSTNAME": "pilot.example.org", "UPLOAD_MAX_REQUEST_MIB": "180"}, (100, 180)),
            ({"RENDER_EXTERNAL_HOSTNAME": "pilot.example.org", "UPLOAD_MAX_FILE_MIB": "80",
              "UPLOAD_MAX_REQUEST_MIB": "180"}, (80, 180)),
            ({"RENDER_EXTERNAL_HOSTNAME": "pilot.example.org", "DEBUG": "True"}, (100, 250)),
        ):
            with self.subTest(settings=overrides):
                result = self._import_settings(**{**production, **overrides})
                self.assertEqual(result.returncode, 0, result.stderr)
                config = json.loads(result.stdout)
                self.assertEqual(config["upload_limits"], [value * 1024**2 for value in (*expected, 10240, 512)])
                self.assertEqual(config["attempts"], {"limit": 30, "window_seconds": 3600})
                self.assertEqual(config["database_budget"], None if config["debug"] else 500_000_000)

    def test_invalid_upload_limits_and_exposed_staging_paths_stop_startup(self):
        for values in (
            {"UPLOAD_MAX_FILE_MIB": "0"}, {"UPLOAD_USER_QUOTA_MIB": "1.5"},
            {"UPLOAD_DATABASE_CAPACITY_BYTES": "0"}, {"UPLOAD_DATABASE_CAPACITY_BYTES": "ten"},
            {"UPLOAD_DATABASE_CAPACITY_BYTES": str(2**63)},
            {"UPLOAD_MAX_REQUEST_MIB": "99"}, {"UPLOAD_STAGING_BUDGET_MIB": "20"},
            {"UPLOAD_STAGING_ROOT": str(self.project_root / "static" / "uploads")},
            {"UPLOAD_STAGING_ROOT": str(self.project_root / "staticfiles")},
            {"UPLOAD_STAGING_ROOT": str(self.project_root)},
        ):
            with self.subTest(settings=values):
                result = self._import_settings(DEBUG="True", **values)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ImproperlyConfigured", result.stderr)

    def test_database_can_use_an_it_trust_root_and_verify_the_host(self):
        result = self._import_settings(
            DEBUG="False", SECRET_KEY="synthetic", DB_ENGINE="postgresql", DB_NAME="local",
            DB_USERNAME="local", DB_PASS="local", DB_HOST="db.example.org", DB_PORT="5432",
            DB_SSLROOTCERT="/private/certs/postgres.crt",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["database"]["OPTIONS"], {
            "sslmode": "verify-full", "sslrootcert": "/private/certs/postgres.crt",
        })

    def test_production_errors_omit_reset_tokens_private_values_and_query_text(self):
        self.import_script += textwrap.dedent(
            """
            import logging.config
            from types import SimpleNamespace
            logging.config.dictConfig(getattr(settings, "LOGGING", {"version": 1}))
            request = SimpleNamespace(resolver_match=SimpleNamespace(view_name="password_reset_confirm"))
            try:
                raise ValueError("private dataset title")
            except ValueError:
                logging.getLogger("django.request").exception(
                    "POST /accounts/password-reset-confirm/user/private-token/",
                    extra={"status_code": 500, "request": request},
                )
            logging.getLogger("django.security.csrf").warning("private-token")
            logging.getLogger("django.db.backends").error("private SQL parameters")
            """
        )
        result = self._import_settings(
            DEBUG="False", SECRET_KEY="synthetic", DB_ENGINE="postgresql", DB_NAME="local",
            DB_USERNAME="local", DB_PASS="local", DB_HOST="db.example.org", DB_PORT="5432",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("password_reset_confirm", result.stderr)
        self.assertIn("500", result.stderr)
        self.assertIn("ValueError", result.stderr)
        self.assertNotIn("private", result.stderr)

    def test_production_database_uses_postgres_ssl_settings(self):
        """
        Production imports configure PostgreSQL with secure defaults
        """
        result = self._import_settings(
            DEBUG="False",
            SECRET_KEY="test-secret",
            DB_ENGINE="postgresql",
            DB_NAME="pilot-db",
            DB_USERNAME="pilot-user",
            DB_PASS="pilot-pass",
            DB_HOST="db.example.com",
            DB_PORT="5432",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(
            payload["database"],
            {
                "ENGINE": "django.db.backends.postgresql",
                "HOST": "db.example.com",
                "NAME": "pilot-db",
                "OPTIONS": {"sslmode": "require"},
                "PASSWORD": "pilot-pass",
                "PORT": "5432",
                "USER": "pilot-user",
                "CONN_HEALTH_CHECKS": True,
                "CONN_MAX_AGE": 60,
            },
        )
        self.assertFalse(payload["debug"])
        self.assertEqual(payload["email_backend"], "apps.pages.email_backend.ResendEmailBackend")
        self.assertEqual(payload["default_from_email"], "")
        self.assertEqual(payload["password_reset_timeout"], 3600)

    def test_production_database_ignores_weaker_sslmode_values(self):
        """
        Production imports always enforce sslmode=require
        """
        result = self._import_settings(
            DEBUG="False",
            SECRET_KEY="test-secret",
            DB_ENGINE="postgresql",
            DB_NAME="pilot-db",
            DB_USERNAME="pilot-user",
            DB_PASS="pilot-pass",
            DB_HOST="db.example.com",
            DB_PORT="5432",
            DB_SSLMODE="disable",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(
            payload["database"]["OPTIONS"],
            {"sslmode": "require"},
        )

    def test_production_requires_secret_key(self):
        """
        Production imports fail when SECRET_KEY is missing
        """
        result = self._import_settings(
            DEBUG="False",
            DB_ENGINE="postgresql",
            DB_NAME="pilot-db",
            DB_USERNAME="pilot-user",
            DB_PASS="pilot-pass",
            DB_HOST="db.example.com",
            DB_PORT="5432",
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ImproperlyConfigured", result.stderr)
        self.assertIn("SECRET_KEY", result.stderr)

    def test_production_rejects_default_secret_key_value(self):
        """
        Production imports fail when SECRET_KEY uses the default value
        """
        result = self._import_settings(
            DEBUG="False",
            SECRET_KEY="Super_Secr3t_9999",
            DB_ENGINE="postgresql",
            DB_NAME="pilot-db",
            DB_USERNAME="pilot-user",
            DB_PASS="pilot-pass",
            DB_HOST="db.example.com",
            DB_PORT="5432",
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ImproperlyConfigured", result.stderr)
        self.assertIn("SECRET_KEY", result.stderr)

    def test_production_database_requires_all_connection_values(self):
        """
        Production imports fail when any database setting is missing
        """
        required_values = {
            "DB_ENGINE": "postgresql",
            "DB_NAME": "pilot-db",
            "DB_USERNAME": "pilot-user",
            "DB_PASS": "pilot-pass",
            "DB_HOST": "db.example.com",
            "DB_PORT": "5432",
        }

        for missing_key in required_values:
            with self.subTest(missing_key=missing_key):
                env = dict(required_values)
                env.pop(missing_key)
                result = self._import_settings(
                    DEBUG="False",
                    SECRET_KEY="test-secret",
                    **env,
                )

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ImproperlyConfigured", result.stderr)
                self.assertIn("production database", result.stderr)
                self.assertIn(missing_key, result.stderr)

    def test_production_uses_only_configured_allowed_hosts(self):
        """
        Production imports keep only configured hosts and Render hostname
        """
        result = self._import_settings(
            DEBUG="False",
            SECRET_KEY="test-secret",
            DB_ENGINE="postgresql",
            DB_NAME="pilot-db",
            DB_USERNAME="pilot-user",
            DB_PASS="pilot-pass",
            DB_HOST="db.example.com",
            DB_PORT="5432",
            ALLOWED_HOSTS="pilot.example.com,api.example.com",
            RENDER_EXTERNAL_HOSTNAME="pilot-app.onrender.com",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(
            payload["allowed_hosts"],
            [
                "pilot.example.com",
                "api.example.com",
                "pilot-app.onrender.com",
            ],
        )
        self.assertEqual(payload["password_reset_base_url"], "https://pilot-app.onrender.com")

    def test_production_uses_only_configured_https_csrf_origins(self):
        """
        Production imports keep only configured HTTPS origins and Render origin
        """
        result = self._import_settings(
            DEBUG="False",
            SECRET_KEY="test-secret",
            DB_ENGINE="postgresql",
            DB_NAME="pilot-db",
            DB_USERNAME="pilot-user",
            DB_PASS="pilot-pass",
            DB_HOST="db.example.com",
            DB_PORT="5432",
            CSRF_TRUSTED_ORIGINS="https://pilot.example.com,https://api.example.com",
            RENDER_EXTERNAL_HOSTNAME="pilot-app.onrender.com",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(
            payload["csrf_trusted_origins"],
            [
                "https://pilot.example.com",
                "https://api.example.com",
                "https://pilot-app.onrender.com",
            ],
        )

    def test_local_debug_can_use_sqlite(self):
        """
        Local debug imports can use SQLite without database settings
        """
        result = self._import_settings(DEBUG="True", SECRET_KEY="local-only")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("django.db.backends.sqlite3", result.stdout)
        self.assertEqual(json.loads(result.stdout)["email_backend"],
                         "django.core.mail.backends.console.EmailBackend")

    def test_parent_application_settings_cannot_poison_subprocess_import(self):
        """
        The subprocess receives defaults instead of parent application values
        """
        poisoned_parent = {
            "TRUSTED_PROXY_HOPS": "not-an-integer",
            "ORCID_BASE_URL": "https://parent.example.invalid",
        }

        with patch.dict(os.environ, poisoned_parent):
            result = self._import_settings(
                DEBUG="True",
                SECRET_KEY="local-only",
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["trusted_proxy_hops"], 0)
        self.assertEqual(
            payload["orcid_base_url"],
            "https://sandbox.orcid.org",
        )


@override_settings(
    DEBUG=False, EMAIL_BACKEND="apps.pages.email_backend.ResendEmailBackend",
    DEFAULT_FROM_EMAIL="", RESEND_API_KEY="test-value-must-stay-private",
    PASSWORD_RESET_BASE_URL="https://materials.example.org", UPLOAD_SITE_QUOTA_BYTES=None,
)
class DeploymentReadinessTests(SimpleTestCase):
    def project_warnings(self, mode, deploy=True):
        with patch.dict(settings.DATABASES["default"], OPTIONS={"sslmode": mode}):
            messages = checks.run_checks(tags=[checks.Tags.security], include_deployment_checks=deploy)
        warnings = [message for message in messages if message.id.startswith("pages.")]
        self.assertNotIn(settings.RESEND_API_KEY, str(warnings))
        return {message.id for message in warnings}

    def test_operator_checks_report_missing_email_quota_and_database_identity(self):
        self.assertEqual(self.project_warnings("require", deploy=False), set())
        self.assertEqual(self.project_warnings("require"), {"pages.W001", "pages.W002", "pages.W003"})

    @override_settings(DEFAULT_FROM_EMAIL="accounts@example.org", UPLOAD_SITE_QUOTA_BYTES=500 * 1024**2)
    def test_configured_services_need_no_live_connections_to_check(self):
        self.assertEqual(self.project_warnings("verify-full"), set())

    @override_settings(DEFAULT_FROM_EMAIL="accounts@example.org", UPLOAD_SITE_QUOTA_BYTES=1024**3,
                       UPLOAD_DATABASE_CAPACITY_IS_DEFAULT=True)
    def test_pilot_database_budget_requires_explicit_review_for_deployment(self):
        self.assertEqual(self.project_warnings("verify-full"), {"pages.W004"})
