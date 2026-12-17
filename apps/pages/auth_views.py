from django.contrib import admin
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView
from django.db import DatabaseError, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_POST

from .forms import SignInForm, StyledPasswordChangeForm
from .rate_limits import consume_rate_limit, get_client_identifier
from .session_policy import AUTHENTICATED_AT_KEY, apply_login_session_policy, has_recent_login


def password_limit_response(request, *, username=None):
    """
    Return a blocking response when a password login cannot proceed

    Parameters
    ----------
    request : HttpRequest
        Incoming password login request.
    username : str or None
        Use the current account when confirming credentials within a session.

    Returns
    -------
    HttpResponse or None
        Rate limit response, service error, or None when login may continue.
    """
    if username is None:
        username = request.POST.get("username", "").strip()
    identifier = f"{get_client_identifier(request)}:{User.normalize_username(username[:150]).casefold()}"

    try:
        decision = consume_rate_limit("password_login", identifier)
    except DatabaseError:
        return HttpResponse("Service unavailable.", status=503)

    if not decision.allowed:
        response = HttpResponse("Too many requests.", status=429)
        response["Retry-After"] = str(decision.retry_after_seconds)
        return response

    return None


def _lock_password_account(request, *, staff=False):
    """Use current account fields for the password form's full user save"""
    user = User.objects.select_for_update().filter(pk=request.user.pk, is_active=True).first()
    if user is None or user.password != request.user.password or (staff and not user.is_staff):
        logout(request)
        return False
    request.user = user
    return True


class RateLimitedPasswordChangeView(PasswordChangeView):
    """Keep the same password policy on both dashboard URLs"""

    form_class = StyledPasswordChangeForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("password_change_done")

    def post(self, request, *args, **kwargs):
        blocked = password_limit_response(request, username=request.user.username)
        if blocked is not None:
            return blocked
        with transaction.atomic():
            if not _lock_password_account(request):
                return redirect("login")
            return super().post(request, *args, **kwargs)


@sensitive_variables()
def confirm_orcid_action(request, *, disconnect=False):
    """Protect identity changes when authentication is no longer recent"""
    if has_recent_login(request):
        return None
    password = request.POST.get("current_password")
    if password:
        blocked = password_limit_response(request, username=request.user.username)
        if blocked is not None:
            return blocked
        if check_password(password, request.user.password):
            request.session[AUTHENTICATED_AT_KEY] = timezone.now().timestamp()
            return None
    return render(request, "accounts/confirm_orcid.html", {
        "disconnect": disconnect,
        "orcid": request.POST.get("orcid", ""),
        "incorrect_password": bool(password),
    })


@login_required
@require_POST
@sensitive_post_parameters()
def confirm_orcid_link(request):
    """Return to the normal OAuth start route after a successful check"""
    blocked = confirm_orcid_action(request)
    if blocked is not None:
        return blocked
    return redirect("orcid_connect")


@sensitive_post_parameters()
def rate_limited_admin_login(request):
    """
    Apply the password limit before Django's admin login view

    Parameters
    ----------
    request : HttpRequest
        Incoming admin login request.

    Returns
    -------
    HttpResponse
        Standard admin response or a generic limiting response.
    """
    if request.method == "POST":
        limit_response = password_limit_response(request)
        if limit_response is not None:
            return limit_response

    response = admin.site.login(request)
    if (
        request.method == "POST"
        and response.status_code == 302
        and request.user.is_authenticated
    ):
        apply_login_session_policy(request, browser_session=True)
    return response


@sensitive_post_parameters()
def rate_limited_admin_password_change(request):
    """Apply the account password limit before the admin password form"""
    if request.method == "POST":
        blocked = password_limit_response(request, username=request.user.username)
        if blocked is not None:
            return blocked
        with transaction.atomic():
            if not _lock_password_account(request, staff=True):
                return redirect("login")
            return admin.site.password_change(request)
    return admin.site.password_change(request)


class HomeLogoutView(LogoutView):
    """
    Offer a logout form on direct visits while keeping logout protected by POST
    """

    http_method_names = ["get", "head", "post", "options"]
    template_name = "accounts/logout.html"

    def get(self, request, *args, **kwargs):
        """
        Show the logout form or return an already signed out visitor home

        Opening or refreshing the logout address must not end a login session.
        The inherited POST handler keeps Django's CSRF and redirect checks.

        Parameters
        ----------
        request : HttpRequest
            Request for the logout page.
        *args : tuple
            Positional arguments supplied by Django.
        **kwargs : dict
            Keyword arguments supplied by Django.

        Returns
        -------
        HttpResponse
            Logout form or redirect to the home page.
        """
        if not request.user.is_authenticated:
            return redirect("index")
        return super().get(request, *args, **kwargs)


class RateLimitedLoginView(LoginView):
    """
    Apply the password login limit before authentication
    """

    authentication_form = SignInForm
    template_name = "accounts/login.html"

    def post(self, request, *args, **kwargs):
        """
        Consume one scoped attempt before processing the login form

        Parameters
        ----------
        request : HttpRequest
            Incoming login request.
        *args : tuple
            Positional arguments supplied by Django.
        **kwargs : dict
            Keyword arguments supplied by Django.

        Returns
        -------
        HttpResponse
            Login response, rate limit denial, or service error.
        """
        limit_response = password_limit_response(request)
        if limit_response is not None:
            return limit_response

        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        """
        Apply the remember choice only after a successful password login

        The normal login flow retains Django's session rotation and redirect
        checks before setting the new session lifetime.

        Parameters
        ----------
        form : SignInForm
            Validated credentials and the optional remember choice.

        Returns
        -------
        HttpResponseRedirect
            Redirect returned by the normal successful login flow.
        """
        response = super().form_valid(form)
        apply_login_session_policy(
            self.request,
            remember_me=form.cleaned_data["remember_me"],
        )
        return response
