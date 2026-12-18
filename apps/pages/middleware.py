import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.deprecation import MiddlewareMixin

from .models import AccountProfile
from .object_hdf5 import ObjectStorageError
from .upload_capacity import upload_pause


class BrowserPrivacyMiddleware(MiddlewareMixin):
    """Constrain executable content without blocking the same origin upload host"""

    def process_request(self, request):
        request.script_nonce = secrets.token_urlsafe(24)

    def process_exception(self, request, exception):
        """Keep storage errors out of attachments and API responses"""
        if not isinstance(exception, ObjectStorageError):
            return None
        message = "Data temporarily unavailable. Please contact the platform team before uploading another copy."
        if "application/json" in request.headers.get("Accept", ""):
            return JsonResponse({"error": message}, status=503)
        return HttpResponse(message, status=503, content_type="text/plain")

    def process_response(self, request, response):
        if response.get("Content-Type", "").startswith("text/html"):
            ancestors = "'self'" if response.get("X-Frame-Options") == "SAMEORIGIN" else "'none'"
            response.setdefault("Content-Security-Policy", (
                "default-src 'self'; base-uri 'none'; object-src 'none'; "
                f"frame-ancestors {ancestors}; script-src 'self' 'nonce-{request.script_nonce}'; "
                "style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' blob: data:"
            ))
            response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response


class UploadRequestLimitsMiddleware(MiddlewareMixin):
    """Apply a request ceiling before CSRF checks can spool multipart attachments"""

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.method != "POST" or request.content_type != "multipart/form-data":
            return None
        route = request.resolver_match.view_name
        maximum = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        if route in {"upload_json", "upload_jobs"}:
            if not request.user.is_authenticated:
                return redirect_to_login(request.path)
            # Keep multipart boundaries and CSRF fields outside the file allowance.
            maximum = settings.PILOT_MAX_UPLOAD_REQUEST_BYTES + 1024 * 1024
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except (ValueError, TypeError):
            length = -1
        if length < 0:
            return HttpResponse("Invalid request size.", status=400)
        if maximum is None or length <= maximum:
            if route in {"upload_json", "upload_jobs"}:
                reason = upload_pause(request.user)
                if reason:
                    if route == "upload_jobs" or request.headers.get("Accept") == "application/x-ndjson":
                        return JsonResponse({"error": reason}, status=409)
                    return redirect("upload_json")
            return None
        error = "This submission is too large. Send fewer or smaller files."
        if route == "upload_jobs" or request.headers.get("Accept") == "application/x-ndjson":
            return JsonResponse({"error": error}, status=413)
        return HttpResponse(error, status=413, content_type="text/plain")


def requires_orcid_account_setup(user):
    """
    Identify verified ORCID accounts that still need initial local credentials

    Ordinary password accounts bypass the profile query entirely.

    Parameters
    ----------
    user : User or AnonymousUser
        Account resolved from the current authenticated session.

    Returns
    -------
    bool
        Whether application access must wait for username and password setup.
    """
    if not user.is_authenticated or not user.is_active or user.has_usable_password():
        return False
    return (
        AccountProfile.objects.filter(
            user_id=user.pk, authenticated_orcid__isnull=False
        )
        .exclude(authenticated_orcid="")
        .exists()
    )


class ORCIDAccountSetupMiddleware(MiddlewareMixin):
    """
    Restrict unfinished ORCID accounts to initial setup and logout
    """

    def process_view(self, request, view_func, view_args, view_kwargs):
        """
        Redirect protected requests after authentication and CSRF checks

        Existing sessions are checked too, so the modal cannot be bypassed with
        a direct request. Authentication parameters and submitted actions are
        never carried forward as onboarding return targets.

        Parameters
        ----------
        request : HttpRequest
            Incoming request with its resolved user and route.
        view_func : callable
            Resolved view that would otherwise handle the request.
        view_args : tuple
            Positional arguments for the resolved view.
        view_kwargs : dict
            Keyword arguments for the resolved view.

        Returns
        -------
        HttpResponseRedirect or None
            Setup redirect, or no intervention for an allowed request.
        """
        request.orcid_setup_required = requires_orcid_account_setup(request.user)
        if not request.orcid_setup_required:
            return None
        if request.resolver_match.view_name in {
            "orcid_setup_credentials",
            "validate_account_credentials",
            "home_logout",
            "session_status",
            "logout",
            "admin:logout",
        }:
            return None

        next_url = reverse("search")
        authentication_path = request.path.startswith(
            ("/login/", "/register/", "/accounts/", "/settings/orcid/", "/admin/login/")
        )
        authentication_parameters = {
            "code", "state", "username", "password", "client_id", "client_secret",
            "access_token", "id_token", "token", "redirect_uri", "scope", "response_type",
        }
        if (
            request.method == "GET"
            and not authentication_path
            and not authentication_parameters.intersection(request.GET)
        ):
            next_url = request.get_full_path()

        setup_url = reverse("orcid_setup_credentials")
        return redirect(f"{setup_url}?{urlencode({'next': next_url})}")
