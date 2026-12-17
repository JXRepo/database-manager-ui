"""Confirm access to the saved inbox from the same signed in browser"""

import logging
import secrets
import unicodedata

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.mail import EmailMessage
from django.db import DatabaseError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_POST

from .models import AccountProfile
from .password_reset import confirmation_fields, password_reset_email_available, recovery_email_digest
from .rate_limits import consume_rate_limit


logger = logging.getLogger(__name__)
CHALLENGE_KEY = "recovery_email_challenge"
LIFETIME_SECONDS = 600


def _pending(request, user):
    """Exclude superseded challenges before presenting the verification field"""
    current = request.session.get(CHALLENGE_KEY)
    if (current and current.get("address") == recovery_email_digest(user)
            and current.get("expires", 0) > timezone.now().timestamp()):
        return current
    return None


def recovery_context(request, profile):
    """Keep email delivery and the confirmation policy visible to the account owner"""
    return {
        "available": password_reset_email_available(),
        "verified": bool(request.user.email and profile.recovery_email_digest == recovery_email_digest(request.user)),
        "pending": bool(_pending(request, request.user)),
    }


@sensitive_variables()
def _code_digest(request, binding, code):
    value = f"{request.session.session_key}:{binding}:{code}"
    return salted_hmac("pages.email.code", value, algorithm="sha256").hexdigest()


@sensitive_variables()
def verify_code(request, challenge, binding, code):
    """Match only the issuing browser, purpose and address before expiry"""
    return bool(
        challenge and challenge.get("expires", 0) > timezone.now().timestamp()
        and len(code) == 8 and code.isascii() and code.isdecimal()
        and constant_time_compare(challenge.get("proof", ""), _code_digest(request, binding, code))
    )


@sensitive_variables()
def send_code(request, address, binding, *, signup=False):
    """Disclose only the digest to session storage after successful delivery"""
    if not request.session.session_key:
        request.session.create()
    code = f"{secrets.randbelow(10**8):08d}"
    destination = "on the registration page" if signup else "in Account Settings"
    message = EmailMessage(
        "Verify your registration email" if signup else "Confirm your recovery email",
        f"Your Materials Simulation Data Platform verification code is {code}.\n\n"
        f"Enter this code {destination} in the browser that requested it within 10 minutes. "
        "Do not share the code. If you did not request it, ignore this message.",
        settings.DEFAULT_FROM_EMAIL, [address],
    )
    try:
        sent = message.send() == 1
    except Exception:
        logger.error("Verification email delivery failed")
        sent = False
    if not sent:
        messages.error(request, "We could not send the verification email. Please try again later.")
        return None
    return {
        "proof": _code_digest(request, binding, code),
        "expires": timezone.now().timestamp() + LIFETIME_SECONDS,
    }


def _send(request):
    address_digest = recovery_email_digest(request.user)
    challenge = send_code(request, request.user.email, address_digest)
    if challenge:
        request.session[CHALLENGE_KEY] = {"address": address_digest, **challenge}
        messages.success(request, "Check your inbox. Enter the latest code here within 10 minutes.")


@transaction.atomic
@sensitive_variables()
def _confirm(request):
    user = User.objects.select_for_update().filter(pk=request.user.pk, is_active=True).first()
    pending = _pending(request, user) if user else None
    code = request.POST.get("code", "").strip()
    if not user or not verify_code(request, pending, recovery_email_digest(user), code):
        messages.error(request, "This code is incorrect or expired. Use the latest code in the original browser.")
        return
    profile, _ = AccountProfile.objects.select_for_update().get_or_create(user=user)
    AccountProfile.objects.filter(pk=profile.pk).update(**confirmation_fields(user))
    request.session.pop(CHALLENGE_KEY, None)
    messages.success(request, "Recovery email verified.")


@login_required
@require_POST
@sensitive_post_parameters()
@sensitive_variables()
def verify_recovery_email(request):
    """Send only to the stored address and rate limit both the account and inbox"""
    action = request.POST.get("action")
    if action not in {"send", "confirm"} or not request.user.email:
        return HttpResponse("Save an email address before verifying it.", status=400)
    if action == "send" and not password_reset_email_available():
        messages.error(request, "Email delivery is temporarily unavailable.")
        return redirect("account_settings")
    account = str(request.user.pk)
    limits = [("verify_email_code", account)]
    if action == "send":
        address = unicodedata.normalize("NFKC", request.user.email).casefold()
        limits = [("verify_email_account", account), ("verify_email_address", address)]
    try:
        for scope, key in limits:
            decision = consume_rate_limit(scope, key)
            if not decision.allowed:
                return HttpResponse(
                    "Too many verification attempts. Please try again later.", status=429,
                    headers={"Retry-After": str(decision.retry_after_seconds)},
                )
        if action == "send":
            _send(request)
        else:
            _confirm(request)
    except DatabaseError:
        return HttpResponse("Email verification is temporarily unavailable.", status=503)
    return redirect("account_settings")
