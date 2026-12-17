"""Deliver account recovery messages outside the public request path"""

import logging
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.db import close_old_connections, connections, reset_queries, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from .models import RecoveryDispatch
from .password_reset import (
    PasswordRecoveryView, StyledPasswordResetForm, password_reset_email_available,
    recovery_email_digest, recovery_lookup,
)


logger = logging.getLogger("django.contrib.auth")


@transaction.atomic
def _take_request():
    """Commit a single claim before contacting an external mail provider"""
    pending = RecoveryDispatch.objects.select_for_update(skip_locked=True).order_by("pk").first()
    if pending is None:
        return None
    # A provider may accept a message even when its response is lost. Never
    # automatically resend a claimed request after a crash or network failure.
    pending.delete()
    return pending


class _RecipientForm(StyledPasswordResetForm):
    """Use Django's standard link generation for exactly one eligible account"""

    def __init__(self, user):
        self.recipient = user
        super().__init__({"email": user.email})

    def get_users(self, email):
        return (self.recipient,)


@sensitive_variables()
def deliver_next():
    """Resolve the current confirmed inbox and discard stale requests"""
    if not settings.PASSWORD_RESET_BASE_URL or not password_reset_email_available():
        return False
    pending = _take_request()
    if not pending:
        return False
    if pending.created_at <= timezone.now() - RecoveryDispatch.MAX_AGE:
        return True
    origin = urlsplit(settings.PASSWORD_RESET_BASE_URL)
    recipients = User.objects.select_related("profile").filter(
        profile__recovery_lookup=pending.destination,
        profile__recovery_verified_at__lte=pending.created_at,
        is_active=True,
    ).exclude(last_login__gt=pending.created_at)
    for user in recipients:
        if (not user.has_usable_password() or not user.email
                or recovery_lookup(user.email) != pending.destination
                or user.profile.recovery_email_digest != recovery_email_digest(user)):
            continue
        form = _RecipientForm(user)
        if form.is_valid():
            form.save(
                domain_override=origin.netloc, use_https=origin.scheme == "https",
                email_template_name=PasswordRecoveryView.email_template_name,
                subject_template_name=PasswordRecoveryView.subject_template_name,
                extra_email_context={"site_name": "Materials Simulation Data Platform"},
            )
    return True


def run_recovery_worker(stopping):
    """Keep email delivery independent of long running uploads and their locks"""
    try:
        while not stopping.is_set():
            try:
                if settings.DEBUG:
                    reset_queries()
                close_old_connections()
                if not deliver_next():
                    stopping.wait(3)
            except Exception:
                logger.error("Account recovery processing failed. Check the database and mail service.")
                stopping.wait(5)
    finally:
        connections.close_all()
