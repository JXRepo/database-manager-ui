from django.apps import AppConfig
from django.conf import settings
from django.core import checks


@checks.register(checks.Tags.security, deploy=True)
def deployment_readiness(app_configs, **kwargs):
    """Report public launch prerequisites without connecting to any service"""
    from .password_reset import password_reset_email_available

    if settings.DEBUG:
        return []
    issues = []
    if not password_reset_email_available():
        issues.append(checks.Warning(
            "Registration and password recovery email are unavailable.",
            hint="Configure an email provider, DEFAULT_FROM_EMAIL and the public HTTPS origin.",
            id="pages.W001",
        ))
    if settings.DATABASES["default"].get("OPTIONS", {}).get("sslmode") != "verify-full":
        issues.append(checks.Warning(
            "The database connection does not verify the server hostname.",
            hint="Set DB_SSLROOTCERT to the trusted database CA file and verify the host with IT.",
            id="pages.W002",
        ))
    if not settings.UPLOAD_SITE_QUOTA_BYTES:
        issues.append(checks.Warning(
            "Uploads have no site quota for the total size of stored JSON objects.",
            hint="Set UPLOAD_SITE_QUOTA_MIB and monitor physical database usage separately.",
            id="pages.W003",
        ))
    if settings.UPLOAD_DATABASE_CAPACITY_IS_DEFAULT:
        issues.append(checks.Warning(
            "The database still uses the default 500 MB pilot budget.",
            hint="Confirm the usable database allocation with IT and set UPLOAD_DATABASE_CAPACITY_BYTES.",
            id="pages.W004",
        ))
    return issues


class PagesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.pages"

    def ready(self):
        """Bind all logins to the revocation policy and hide unused admin tools"""
        from django.contrib import admin
        from django.contrib.auth.signals import user_logged_in
        from rest_framework.authtoken.models import TokenProxy

        from apps.dyn_dt.models import HideShowFilter, ModelFilter, PageItems
        from .session_policy import bind_session_revision

        user_logged_in.connect(bind_session_revision, dispatch_uid="pages.bind_session_revision")
        # Admin autodiscovery also registers the template's unused table and token tools.
        for model in (PageItems, HideShowFilter, ModelFilter, TokenProxy):
            if admin.site.is_registered(model):
                admin.site.unregister(model)
