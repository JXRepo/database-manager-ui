import math
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.cache import patch_cache_control
from django.utils.deprecation import MiddlewareMixin
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import AccountProfile
from .temporary_selections import rotate_selection_session


REGISTRATION_KEY = "pending_registration"
SESSION_DEADLINE_KEY = "login_expires_at"
SESSION_REMEMBER_KEY = "login_remember_me"
SESSION_REVISION_KEY = "login_revision"
AUTHENTICATED_AT_KEY = "login_authenticated_at"
DEFAULT_LOGIN_AGE = 30 * 24 * 60 * 60
REMEMBERED_SESSION_AGE = 365 * 24 * 60 * 60
RENEWAL_INTERVAL = 24 * 60 * 60


def _session_revision(request, user):
    """Fetch both account flags once per request without creating missing profiles"""
    revision, dismissed_at = (
        AccountProfile.objects.filter(user_id=user.pk)
        .values_list("session_revision", "getting_started_dismissed_at").first()
        or (0, None)
    )
    request.getting_started_dismissed = dismissed_at is not None
    return revision


def bind_session_revision(sender, request, user, **kwargs):
    """Bind only fresh logins, never an old cookie returning after revocation"""
    request.session.pop(REGISTRATION_KEY, None)
    request.session[SESSION_REVISION_KEY] = _session_revision(request, user)
    request.session[AUTHENTICATED_AT_KEY] = timezone.now().timestamp()


def has_recent_login(request):
    """Keep the five minute confirmation window independent of session renewal"""
    verified = request.session.get(AUTHENTICATED_AT_KEY)
    return type(verified) in (int, float) and 0 <= timezone.now().timestamp() - verified < 300


@never_cache
@require_GET
def session_status(request):
    """Let open pages detect sign out or an account switch without renewing a login"""
    return JsonResponse({"account": str(request.user.pk) if request.user.is_authenticated else None})


@login_required
@require_POST
@transaction.atomic
def sign_out_others(request):
    """Invalidate other login revisions and rotate this session without extending it"""
    user = User.objects.select_for_update().get(pk=request.user.pk)
    profile, _ = AccountProfile.objects.select_for_update().get_or_create(user=user)
    if not user.is_active or profile.session_revision != request.session.get(SESSION_REVISION_KEY, 0):
        logout(request)
        return redirect("login")
    profile.session_revision += 1
    profile.save(update_fields=["session_revision"])
    rotate_selection_session(request)
    request.session[SESSION_REVISION_KEY] = profile.session_revision
    messages.success(request, "Other sessions signed out. You are still signed in here.")
    return redirect("account_settings")


def apply_login_session_policy(request, remember_me=False, *, browser_session=False):
    """
    Start a persistent login or a short browser session for admin authentication

    Ordinary logins expire after thirty days. Remembered logins can renew on
    normal page visits, while admin login retains its shorter fixed deadline.

    Parameters
    ----------
    request : HttpRequest
        Request carrying the authenticated session.
    remember_me : bool
        Whether the user explicitly chose to renew their login as they use it.
    browser_session : bool
        Whether to use the short browser session reserved for admin login.
    """
    browser_session = browser_session or getattr(getattr(request, "user", None), "is_staff", False)
    if browser_session:
        age = settings.SESSION_COOKIE_AGE
        remember_me = False
    else:
        age = REMEMBERED_SESSION_AGE if remember_me else DEFAULT_LOGIN_AGE
    deadline = timezone.now() + timedelta(seconds=age)
    request.session[SESSION_DEADLINE_KEY] = deadline.timestamp()
    request.session[SESSION_REMEMBER_KEY] = remember_me
    request.session.set_expiry(0 if browser_session else deadline)


class LoginSessionExpiryMiddleware(MiddlewareMixin):
    """
    Enforce login deadlines before protected views or ORCID onboarding
    """

    def process_request(self, request):
        """
        Invalidate expired sessions even if the browser retains their cookie

        Existing sessions without policy metadata receive the ordinary default
        once. Expired sessions cannot become eligible for renewal again.

        Parameters
        ----------
        request : HttpRequest
            Request whose user has been resolved by authentication middleware.
        """
        if not request.user.is_authenticated:
            return

        revision = request.session.get(SESSION_REVISION_KEY, 0)
        if type(revision) is not int or revision != _session_revision(request, request.user):
            logout(request)
            return

        if SESSION_DEADLINE_KEY not in request.session:
            apply_login_session_policy(request)
            return

        deadline = request.session[SESSION_DEADLINE_KEY]
        if (
            type(deadline) not in (int, float)
            or not math.isfinite(deadline)
            or timezone.now().timestamp() >= deadline
            or not isinstance(request.session.get(SESSION_REMEMBER_KEY, False), bool)
            or (request.user.is_staff and (
                not request.session.get_expire_at_browser_close()
                or request.session.get(SESSION_REMEMBER_KEY)
                or deadline > timezone.now().timestamp() + settings.SESSION_COOKIE_AGE
            ))
        ):
            logout(request)

    def process_response(self, request, response):
        """
        Renew remembered logins on successful page visits at most once per day

        JSON polling, AJAX calls, redirects, and failed requests do not count
        as normal use. The session middleware saves the new cookie and expiry.

        Parameters
        ----------
        request : HttpRequest
            Request after its view has finished processing.
        response : HttpResponse
            Response whose content distinguishes a page visit from polling.

        Returns
        -------
        HttpResponse
            Unchanged response with any renewal stored in the session.
        """
        if request.user.is_authenticated or request.path.startswith(("/accounts/", "/login/", "/register/", "/logout/")):
            patch_cache_control(response, private=True, no_store=True)

        if (
            not request.user.is_authenticated
            or request.session.get(SESSION_REMEMBER_KEY) is not True
            or request.method != "GET"
            or response.status_code != 200
            or not response.get("Content-Type", "").startswith("text/html")
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        ):
            return response

        now = timezone.now()
        deadline = request.session[SESSION_DEADLINE_KEY]
        remaining = deadline - now.timestamp()
        if 0 < remaining <= REMEMBERED_SESSION_AGE - RENEWAL_INTERVAL:
            new_deadline = now + timedelta(seconds=REMEMBERED_SESSION_AGE)
            request.session[SESSION_DEADLINE_KEY] = new_deadline.timestamp()
            request.session.set_expiry(new_deadline)
        return response
