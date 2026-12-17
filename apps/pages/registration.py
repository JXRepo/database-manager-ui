"""Require browser bound inbox confirmation before creating a research account"""

import unicodedata

from django import forms
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.sessions.models import Session
from django.db import DatabaseError, IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from .forms import SignUpForm
from .models import AccountProfile
from .orcid_auth import register_verified_orcid
from .password_reset import confirmation_fields, password_reset_email_available
from .rate_limits import consume_rate_limit, get_client_identifier
from .recovery_email import LIFETIME_SECONDS, send_code, verify_code
from .session_policy import REGISTRATION_KEY, apply_login_session_policy
from .upload_capacity import check_capacity, new_uploads_paused


class RegistrationEmailForm(forms.Form):
    """Ask for only the address until it has been confirmed"""

    email = forms.EmailField(max_length=254, widget=forms.EmailInput(attrs={
        "class": "form-control", "autocomplete": "email", "placeholder": "Email address",
    }))


def _limit(*limits):
    for scope, key in limits:
        result = consume_rate_limit(scope, key)
        if not result.allowed:
            return HttpResponse(
                "Too many registration attempts. Please try again later.", status=429,
                headers={"Retry-After": str(result.retry_after_seconds)},
            )
    return None


def _binding(pending, address):
    return f"register:{pending.get('orcid', '')}:{address}"


def _is_current(request, pending):
    """Serialize consumption with deletion of the previous database session"""
    session = Session.objects.select_for_update().filter(
        session_key=request.session.session_key, expire_date__gt=timezone.now(),
    ).first()
    return bool(session and session.get_decoded().get(REGISTRATION_KEY) == pending
                and pending.get("expires", 0) > timezone.now().timestamp())


def _expired(request):
    request.session.pop(REGISTRATION_KEY, None)
    messages.error(request, "Verification expired. Start again to receive a new code.")
    return redirect("register")


@sensitive_variables()
def _issue(request, pending, form, client):
    if not password_reset_email_available() or not form.is_valid():
        return None
    address = form.cleaned_data["email"]
    normalized = unicodedata.normalize("NFKC", address).casefold()
    denied = _limit(("signup_send", client), ("verify_email_address", normalized))
    if denied:
        return denied
    challenge = send_code(request, address, _binding(pending, address), signup=True)
    if challenge:
        if pending.get("orcid"):
            challenge["expires"] = min(challenge["expires"], pending["expires"])
        request.session[REGISTRATION_KEY] = {**pending, **challenge, "email": address}
        request.session.set_expiry(LIFETIME_SECONDS)
    return redirect("register")


@transaction.atomic
@sensitive_variables()
def _confirm(request, pending):
    if not pending.get("proof") or not _is_current(request, pending):
        return _expired(request)
    address = pending["email"]
    if not verify_code(request, pending, _binding(pending, address), request.POST.get("code", "").strip()):
        messages.error(request, "Incorrect or expired code. Use the latest code in this browser.")
        return redirect("register")
    if pending.get("orcid"):
        return register_verified_orcid(request, pending)
    request.session.cycle_key()
    request.session[REGISTRATION_KEY] = {
        "email": address, "verified": True, "expires": timezone.now().timestamp() + LIFETIME_SECONDS,
    }
    request.session.set_expiry(LIFETIME_SECONDS)
    return redirect("register")


@transaction.atomic
@sensitive_variables()
def _create(request, pending, form):
    if not _is_current(request, pending):
        return _expired(request)
    if request.POST.get("email") != pending["email"]:
        form.add_error("email", "Use the verified email or start again to change it.")
        return None
    if not form.is_valid():
        return None
    try:
        with transaction.atomic():
            user = form.save()
            AccountProfile.objects.create(user=user, **confirmation_fields(user))
    except IntegrityError:
        form.add_error("username", "A user with that username already exists. Please try again.")
        return None
    login(request, user)
    apply_login_session_policy(request)
    return redirect("search")


@never_cache
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
@sensitive_variables()
def register_view(request):
    """Send an inbox code, confirm it and then accept credentials in the same browser"""
    if request.user.is_authenticated:
        return redirect("search")
    pending = request.session.get(REGISTRATION_KEY, {})
    if pending and pending.get("expires", 0) <= timezone.now().timestamp():
        return _expired(request)
    verified = pending.get("verified", False)
    form = SignUpForm(initial={"email": pending["email"]}) if verified else RegistrationEmailForm()
    if request.method == "POST":
        client = get_client_identifier(request)
        action = request.POST.get("action", "create")
        if action == "restart":
            request.session.pop(REGISTRATION_KEY, None)
            return redirect("register")
        try:
            if action == "send" and not verified:
                form = RegistrationEmailForm(request.POST)
                result = _issue(request, pending, form, client)
                if result:
                    return result
            elif action == "confirm" and pending.get("proof"):
                denied = _limit(("signup_code_ip", client), ("signup_code", request.session.session_key))
                if not denied and pending.get("orcid"):
                    check_capacity()
                return denied or _confirm(request, pending)
            else:
                denied = _limit(("registration", client))
                if denied:
                    return denied
                if verified and action == "create":
                    # Capture a new storage cutoff before the form assigns date_joined.
                    check_capacity()
                    data = request.POST.copy()
                    data["email"] = pending["email"]
                    form = SignUpForm(data)
                    result = _create(request, pending, form)
                    if result:
                        return result
                else:
                    messages.error(request, "Verify your email before creating an account.")
        except DatabaseError:
            return HttpResponse("Registration is temporarily unavailable. Please try again later.", status=503)
    available = password_reset_email_available()
    return render(request, "accounts/register.html", {
        "form": form, "available": available, "verified": verified,
        "new_uploads_paused": available and new_uploads_paused(),
        "pending": bool(pending.get("proof")), "address": pending.get("email"), "orcid": pending.get("orcid"),
    })
