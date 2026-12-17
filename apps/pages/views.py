import json
import math
from contextlib import closing
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED
from decimal import Decimal, ROUND_HALF_UP, localcontext
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.shortcuts import render, redirect, get_object_or_404
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.conf import settings
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.models import User
from apps.pages.models import Product
from django.core import serializers
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Exists, OuterRef, Q
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.urls import reverse
from django.utils import timezone
from django.template.loader import render_to_string

from .models import *
from .object_hdf5 import ObjectStorageError
from .object_storage import with_object_labels
from .research_collections import accessible_objects
from .forms import AccountSettingsForm, ORCIDAccountSetupForm, SignUpForm, JSONUploadForm
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from apps.dyn_api.helpers import validate_json
from apps.dyn_api.metadata_compat import MECHANICAL_RESULT_GROUPS, field_name, field_value, metadata_view, set_field_value
from numbers import Number

from .rate_limits import consume_rate_limit, get_client_identifier
from .session_policy import apply_login_session_policy
from .my_data_filters import filter_my_data_objects
from .collection_navigation import navigation_context, object_graph_links
from .graph_access import includes_record, read_scope
from .assistant import help_reply, read_context, sign_context
from .detail_metadata import VISUALIZED_DETAIL_FIELDS, ordered_metadata_items
from .mechanical_csv import write_mechanical_csv
from .advanced_search import (
    DATA_FIELD_CHOICES,
    DATA_FIELD_TYPES,
    MAX_CONDITIONS,
    OPERATOR_CHOICES,
    get_field_option,
    get_field_operators,
    matches_conditions,
    matches_whole_words,
    parse_conditions,
)
from .orcid_auth import (
    ORCID_TRANSACTION_SESSION_KEY,
    ORCIDFlowError,
    _sanitize_next_url,
    complete_orcid_link,
    complete_orcid_login,
    consume_orcid_transaction,
    normalize_orcid,
    start_orcid_transaction,
)
from .notifications import build_shared_data_notification_message
from .upload_unwrap import object_paths, objects_at_paths
from apps.dyn_api.required_schema import field_path
from .upload_services import (
    UploadIdentifierConflict,
    UploadQuotaExceeded,
    PreparedJSONData,
    UploadResourceLimitError,
    canonical_json_size,
    consume_upload_progress,
    generate_data_identifier,
    identifier_query,
    iter_save_prepared_json_data,
    validate_json_depth,
    validate_upload_files,
)

SHORT_NUMERIC_ARRAY_INLINE_LIMIT = 6
ASSISTANT_MAX_QUESTION_LENGTH = 600
SHARE_USERNAME_KEY = "username"
UPLOAD_ISSUE_CATEGORIES = (
    ("invalid_file", "Invalid JSON file", "Fix the JSON syntax."),
    ("invalid_structure", "Invalid JSON structure", "Use a list or dictionary of data objects."),
    ("conflicting_fields", "Conflicting fields", "Make these values agree"),
    ("empty_file", "No data objects", "Add at least one data object to this file."),
    ("file_size", "File size limit", "Split this file into smaller JSON files."),
    ("json_depth", "Too many nested levels", "Reduce the nesting of JSON objects and lists."),
    ("invalid_number", "Invalid numeric values", "Replace NaN and Infinity with finite JSON numbers."),
    ("invalid_unicode", "Invalid text encoding", "Save valid text as UTF-8 JSON."),
    ("missing_required", "Missing required fields", "Add"),
    ("empty_values", "Empty values", "Fill in"),
    ("invalid_identifier", "Invalid identifier", "Use a text identifier without surrounding spaces, or remove it."),
    ("duplicate_identifier", "Duplicate identifiers", "Remove an already uploaded object; use a unique identifier for a different object."),
    ("invalid_share_structure", "Invalid sharing entries", 'Use "all", "c", or a JSON object with sharing details.'),
    ("invalid_access", "Invalid access metadata", 'Use "all" (public) or "c" (private).'),
    ("public_share_username", "Usernames in public data", 'Remove username from shared_with when access_type is "all".'),
    ("unknown_share_user", "Unknown shared users", "Use an existing platform username."),
    ("self_share", "Invalid share targets", "Remove your own username from shared_with."),
    ("storage_limit", "Storage limit", "Free up storage or upload less data."),
    ("save_error", "File could not be saved", "Try uploading this file again."),
)
MECHANICAL_BC_VERTICES = (
    "V000",
    "V100",
    "V010",
    "V110",
    "V001",
    "V101",
    "V011",
    "V111",
)
ORCID_AUTH_SCOPE = "/authenticate"


def index(request):
    """
    Show the landing page while retaining the current login session

    Parameters
    ----------
    request : HttpRequest
        Visitor or signed in user's request for the site home page.

    Returns
    -------
    HttpResponse
        Landing page with navigation appropriate to the login state.
    """

    return render(request, "pages/index.html")


def healthz_view(request):
    """Return application readiness based on a live database query"""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)

    return JsonResponse({"status": "ok"})

# Components
def color(request):
  context = {
    'segment': 'color'
  }
  return render(request, "pages/color.html", context)

def typography(request):
  context = {
    'segment': 'typography'
  }
  return render(request, "pages/typography.html", context)

def icon_feather(request):
  context = {
    'segment': 'feather_icon'
  }
  return render(request, "pages/icon-feather.html", context)

def sample_page(request):
  context = {
    'segment': 'sample_page',
  }
  return render(request, 'pages/sample-page.html', context)


def register_view(request):
  """
  Register a new user and start an ordinary fixed login session

  Registration uses the thirty day default without remembered session renewal.

  Parameters
  ----------
  request : HttpRequest
      Request to display or submit the registration form.

  Returns
  -------
  HttpResponse
      Registration form, rate limit response, or redirect after login.
  """
  if request.method == "POST":
    try:
      decision = consume_rate_limit(
        "registration",
        get_client_identifier(request),
      )
    except DatabaseError:
      return HttpResponse("Service unavailable.", status=503)

    if not decision.allowed:
      response = HttpResponse("Too many requests.", status=429)
      response["Retry-After"] = str(decision.retry_after_seconds)
      return response

    form = SignUpForm(request.POST)
    if form.is_valid():
      user = form.save()
      login(request, user)
      apply_login_session_policy(request)
      return redirect("search")
  else:
    form = SignUpForm()

  return render(request, "accounts/register.html", {"form": form})


@login_required
def account_settings_view(request):
    """
    Update the signed in user's account and optional research details

    Parameters
    ----------
    request : HttpRequest
        Authenticated settings request with optional submitted form data.

    Returns
    -------
    HttpResponse
        Settings form or a redirect after saving valid changes.
    """
    profile, _created = AccountProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        form = AccountSettingsForm(request.POST, instance=request.user)

        if form.is_valid():
            form.save()
            for field_name in form.profile_field_names:
                setattr(profile, field_name, form.cleaned_data[field_name])
            profile.save(update_fields=form.profile_field_names)
            messages.success(request, "Account settings updated.")
            return redirect("account_settings")
    else:
        form = AccountSettingsForm(instance=request.user)

    return render(
        request,
        "accounts/settings.html",
        {"form": form, "profile": profile},
    )


@login_required
@require_POST
def orcid_disconnect_view(request):
    """
    Disconnect the current account only when a local password remains available

    Serialize identity changes with OAuth callbacks and reject stale forms.
    Existing account data and legacy profile text are not removed.

    Parameters
    ----------
    request : HttpRequest
        Authenticated POST containing the displayed verified ORCID iD.

    Returns
    -------
    HttpResponse
        Settings redirect with the result or an inactive account refusal.
    """
    with transaction.atomic():
        current_user = User.objects.select_for_update().filter(pk=request.user.pk).first()
        if current_user is None or not current_user.is_active:
            return HttpResponse("Account unavailable.", status=403)
        profile = (
            AccountProfile.objects.select_for_update().filter(user=current_user).first()
        )
        if profile is None or not profile.authenticated_orcid:
            messages.info(request, "ORCID is already disconnected.")
            return redirect("account_settings")
        if request.POST.get("orcid") != profile.authenticated_orcid:
            messages.error(request, "Your ORCID connection changed. Please try again.")
            return redirect("account_settings")
        if not current_user.has_usable_password():
            return redirect("orcid_setup_credentials")

        profile.authenticated_orcid = None
        profile.orcid_authenticated_at = None
        profile.orcid_disconnected_at = timezone.now()
        profile.save(
            update_fields=[
                "authenticated_orcid",
                "orcid_authenticated_at",
                "orcid_disconnected_at",
            ]
        )

    request.session.pop(ORCID_TRANSACTION_SESSION_KEY, None)
    messages.success(
        request,
        "ORCID disconnected. You can still sign in with your username and password.",
    )
    return redirect("account_settings")


@login_required
@require_http_methods(["GET", "POST"])
def orcid_setup_credentials_view(request):
    """
    Require a chosen username and password before using an ORCID account

    Update the same account under a lock and retain its current login session.
    Completing setup never disconnects the verified identity.

    Parameters
    ----------
    request : HttpRequest
        Authenticated request to display or submit the required setup modal.

    Returns
    -------
    HttpResponse
        Setup modal with errors or a safe local redirect after completion.
    """
    next_url = _sanitize_next_url(
        request,
        request.POST.get("next") if request.method == "POST" else request.GET.get("next"),
    )
    if not next_url.startswith(("/", "http://", "https://")):
        next_url = reverse("search")
    with transaction.atomic():
        current_user = User.objects.select_for_update().filter(pk=request.user.pk).first()
        if current_user is None or not current_user.is_active:
            return HttpResponse("Account unavailable.", status=403)
        if current_user.has_usable_password():
            return redirect("search")
        profile = (
            AccountProfile.objects.select_for_update().filter(user=current_user).first()
        )
        if profile is None or not profile.authenticated_orcid:
            return HttpResponse("Account setup is unavailable.", status=403)
        if request.method == "POST" and request.POST.get("orcid") != profile.authenticated_orcid:
            messages.error(request, "Your ORCID connection changed. Please try again.")
            return redirect("orcid_setup_credentials")

        setup_form = ORCIDAccountSetupForm(
            request.POST if request.method == "POST" else None,
            instance=current_user,
            prefix="orcid_setup",
            initial={"username": ""},
        )
        if request.method == "POST" and setup_form.is_valid():
            try:
                with transaction.atomic():
                    updated_user = setup_form.save()
            except IntegrityError:
                setup_form.add_error("username", "A user with that username already exists.")
            else:
                update_session_auth_hash(request, updated_user)
                request.session.pop("orcid_disconnect_confirmation", None)
                request.session.pop("orcid_setup_requested", None)
                messages.success(request, "Username and password set successfully.")
                return redirect(next_url)

    return render(
        request,
        "accounts/orcid_setup.html",
        {
            "profile": profile,
            "orcid_setup_form": setup_form,
            "next_url": next_url,
        },
    )


def _get_orcid_base_url():
    """
    Return the configured ORCID base URL without a trailing slash
    """
    return getattr(settings, "ORCID_BASE_URL", "https://sandbox.orcid.org").rstrip("/")


def _get_orcid_redirect_uri(request):
    """
    Return the redirect URI registered with ORCID
    """
    configured_uri = getattr(settings, "ORCID_REDIRECT_URI", "").strip()

    if configured_uri:
        return configured_uri

    return request.build_absolute_uri(reverse("orcid_callback"))


def _build_orcid_authorization_url(request, state, client_id):
    """
    Build the ORCID authorization URL for login or account linking
    """
    query = urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "scope": ORCID_AUTH_SCOPE,
            "redirect_uri": _get_orcid_redirect_uri(request),
            "state": state,
        }
    )
    return f"{_get_orcid_base_url()}/oauth/authorize?{query}"


def _exchange_orcid_authorization_code(code, redirect_uri):
    """
    Exchange an ORCID authorization code for token response data
    """
    body = urlencode(
        {
            "client_id": settings.ORCID_CLIENT_ID,
            "client_secret": settings.ORCID_CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
    ).encode("utf-8")
    request = Request(
        f"{_get_orcid_base_url()}/oauth/token",
        data=body,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )

    with urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def _start_orcid_authorization(request, intent, user_id, failure_url, message):
    """
    Start one rate limited ORCID authorization transaction

    Store the browser's login preference without changing an existing session.

    Parameters
    ----------
    request : HttpRequest
        Request carrying a local redirect and optional persistence choice.
    intent : str
        Login or link action to authorize.
    user_id : int or None
        Account initiating a link action.
    failure_url : str
        Local destination when provider setup is unavailable.
    message : str
        User facing explanation when provider setup is unavailable.

    Returns
    -------
    HttpResponse
        Provider authorization redirect or a controlled failure response.
    """
    had_transaction = ORCID_TRANSACTION_SESSION_KEY in request.session
    request.session.pop(ORCID_TRANSACTION_SESSION_KEY, None)
    if had_transaction:
        request.session.save()

    client_id = getattr(settings, "ORCID_CLIENT_ID", "")
    client_secret = getattr(settings, "ORCID_CLIENT_SECRET", "")

    if not isinstance(client_id, str) or not client_id.strip():
        messages.error(request, message)
        return redirect(failure_url)
    if not isinstance(client_secret, str) or not client_secret.strip():
        messages.error(request, message)
        return redirect(failure_url)

    try:
        decision = consume_rate_limit(
            "orcid_start",
            get_client_identifier(request),
        )
    except DatabaseError:
        return HttpResponse("Service unavailable.", status=503)

    if not decision.allowed:
        response = HttpResponse("Too many requests.", status=429)
        response["Retry-After"] = str(max(1, decision.retry_after_seconds))
        return response

    state = start_orcid_transaction(
        request,
        intent,
        user_id=user_id,
        next_url=request.GET.get("next", ""),
        remember_me=intent == "login" and request.GET.get("remember_me") == "on",
    )
    return redirect(
        _build_orcid_authorization_url(
            request,
            state,
            client_id.strip(),
        )
    )


@require_GET
def orcid_login_view(request):
    """
    Redirect an anonymous user to ORCID sign in
    """
    return _start_orcid_authorization(
        request,
        intent="login",
        user_id=None,
        failure_url=settings.LOGIN_URL,
        message="ORCID sign in is not configured yet.",
    )


@login_required
@require_GET
def orcid_connect_view(request):
    """
    Redirect the signed in user to ORCID account linking
    """
    return _start_orcid_authorization(
        request,
        intent="link",
        user_id=request.user.pk,
        failure_url="account_settings",
        message="ORCID connection is not configured yet.",
    )


@require_GET
def orcid_callback_view(request):
    """
    Complete one consumed ORCID login or route a valid link safely

    Parameters
    ----------
    request : HttpRequest
        Provider callback request carrying state and authorization results.

    Returns
    -------
    HttpResponse
        Login result or a fixed local error redirect.
    """
    try:
        orcid_transaction = consume_orcid_transaction(
            request,
            request.GET.get("state"),
        )
    except ORCIDFlowError:
        messages.error(request, "ORCID sign in could not be verified.")
        return redirect(settings.LOGIN_URL)

    failure_url = (
        "account_settings"
        if orcid_transaction.intent == "link"
        else settings.LOGIN_URL
    )

    if "error" in request.GET:
        messages.error(request, "ORCID authorization was cancelled.")
        return redirect(failure_url)

    code = request.GET.get("code")
    if not isinstance(code, str) or not code.strip():
        messages.error(request, "ORCID did not return an authorization code.")
        return redirect(failure_url)

    try:
        token_data = _exchange_orcid_authorization_code(
            code,
            _get_orcid_redirect_uri(request),
        )
    except (
        HTTPError,
        URLError,
        TimeoutError,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ):
        messages.error(request, "ORCID sign in failed. Please try again.")
        return redirect(failure_url)

    if type(token_data) is not dict:
        messages.error(request, "ORCID sign in failed. Please try again.")
        return redirect(failure_url)

    access_token = token_data.get("access_token")
    if not isinstance(access_token, str) or not access_token.strip():
        messages.error(request, "ORCID sign in failed. Please try again.")
        return redirect(failure_url)

    try:
        orcid = normalize_orcid(token_data.get("orcid"))
    except ORCIDFlowError:
        messages.error(request, "ORCID sign in failed. Please try again.")
        return redirect(failure_url)

    if orcid_transaction.intent == "link":
        return complete_orcid_link(
            request,
            orcid_transaction,
            orcid,
            access_token=access_token,
        )

    return complete_orcid_login(
        request,
        orcid,
        orcid_transaction.next_url,
        remember_me=orcid_transaction.remember_me,
        access_token=access_token,
    )


def _get_shared_with_entries(data):
    """
    Return normalized sharing entries from one JSON object

    Parameters
    ----------
    data : dict
        Parsed JSON data object.

    Returns
    -------
    list
        Sharing entries from the top-level shared_with field.
    """
    shared_with = metadata_view(data).get("shared_with", [])

    if isinstance(shared_with, list):
        return shared_with

    if isinstance(shared_with, dict):
        return [shared_with]

    return []


def _get_upload_access_type(data):
    """
    Return the stored access type for an uploaded JSON object

    Parameters
    ----------
    data : dict
        Parsed JSON data object.

    Returns
    -------
    str
        The stored access type, either all or c.
    """
    for item in _get_shared_with_entries(data):
        if not isinstance(item, dict):
            continue

        access_type = str(item.get("access_type", "c")).strip().casefold()

        if access_type == "all":
            return "all"

    return "c"


def _get_share_username(item):
    """
    Return the username value from one sharing entry

    Parameters
    ----------
    item : dict
        One shared_with entry from the uploaded JSON metadata.

    Returns
    -------
    str
        The stripped username value.
    """
    if not isinstance(item, dict):
        return ""

    return str(item.get(SHARE_USERNAME_KEY, "")).strip()


def _add_upload_issue(upload_issues, category, message="", fields=()):
    """
    Add one upload issue to its display category

    Uploaded field aliases can contain invalid Unicode. Replace those characters
    so the error report itself remains readable and serializable.

    Parameters
    ----------
    upload_issues : dict
        Field names and problem descriptions grouped by category.
    category : str
        Issue category key.
    message : str, optional
        One specific problem, without repeated correction instructions.
    fields : iterable of str, optional
        Field names to list separately within this category.
    """
    group = upload_issues.setdefault(category, {"fields": [], "messages": []})
    group["fields"].extend(_upload_label(field) for field in fields)
    if message:
        group["messages"].append(_upload_label(message))


def _upload_issue_groups(upload_issues):
    """
    Give each issue category its own problem list and correction guidance

    Parameters
    ----------
    upload_issues : dict
        Field names and problem descriptions grouped by category.

    Returns
    -------
    list
        Template context for the categories that contain problems.
    """
    groups = []
    for category, label, guidance in UPLOAD_ISSUE_CATEGORIES:
        if category in upload_issues:
            groups.append({
                "category": category, "label": label, "guidance": guidance,
                "fields": list(dict.fromkeys(upload_issues[category]["fields"])),
                "messages": list(dict.fromkeys(upload_issues[category]["messages"])),
            })
    return groups


def _upload_object_positions(positions):
    """
    Describe affected object positions with consecutive ranges

    Parameters
    ----------
    positions : list of int
        Nonempty positions in original file order.

    Returns
    -------
    str
        One-based positions without omitting any affected object.
    """
    ranges = []
    start = previous = positions[0]
    for position in positions[1:]:
        if position != previous + 1:
            ranges.append(str(start) if start == previous else f"{start}–{previous}")
            start = position
        previous = position
    ranges.append(str(start) if start == previous else f"{start}–{previous}")
    return ", ".join(ranges)


def _summarize_upload_fixes(objects, total_objects):
    """
    Combine identical correction groups without losing their affected objects

    Parameters
    ----------
    objects : list of dict
        Failed object reports with categorized correction groups.
    total_objects : int
        All objects checked in the file, including valid neighbors.

    Returns
    -------
    list of dict
        Distinct fixes in first occurrence order with their exact scope.
    """
    fixes = {}
    for obj in objects:
        for group in obj["groups"]:
            key = (group["category"], tuple(group["fields"]), tuple(group["messages"]))
            if key not in fixes:
                fixes[key] = {"groups": [group], "positions": []}
            fixes[key]["positions"].append(obj["position"])
    for fix in fixes.values():
        positions = fix["positions"]
        fix["count"] = len(positions)
        if len(positions) == total_objects:
            fix["scope"] = f"All {total_objects} objects"
        else:
            label = "Object" if len(positions) == 1 else "Objects"
            fix["scope"] = f"{label} {_upload_object_positions(positions)}"
        fix["expand_scope"] = len(fix["scope"]) > 80
    return list(fixes.values())


def _get_upload_issue_messages(upload_files):
    """
    Render escaped feedback in file order and then data object order

    Django messages carries the rendered report across the upload redirect.
    The template escapes filenames, titles, identifiers, and problem text.

    Parameters
    ----------
    upload_files : list of dict
        File reports containing their own issues and ordered object reports.

    Returns
    -------
    list of str
        One rendered report, or an empty list when every file was uploaded.
    """
    if not any(file_report["status"] == "failed" for file_report in upload_files):
        return []

    files = []
    for file_report in upload_files:
        objects = []
        failed_objects = file_report["objects"] if file_report["status"] == "failed" else []
        for object_report in failed_objects:
            groups = _upload_issue_groups(object_report["issues"])
            for group in groups:
                if group["category"] == "invalid_structure":
                    group["guidance"] = ("Correct the value type"
                                         if group["fields"] else
                                         "Replace this entry with a JSON object containing the required fields.")
            if groups:
                objects.append({**object_report, "groups": groups})
        groups = _upload_issue_groups(file_report["issues"]) if file_report["status"] == "failed" else []
        fixes = _summarize_upload_fixes(objects, len(file_report["objects"])) if len(objects) > 1 else []
        files.append({**file_report, "groups": groups, "objects": objects, "fixes": fixes})
    return [render_to_string("includes/upload_issue_report.html", {"upload_files": files})]


def _resolve_upload_access_metadata(data, owner):
    """
    Resolve upload access type and username sharing metadata

    Parameters
    ----------
    data : dict
        Parsed JSON data object.
    owner : User
        User uploading the data object.

    Returns
    -------
    tuple
        Stored access type, resolved shared users, and issue dictionaries.
    """
    users = []
    issues = []
    seen_user_ids = set()
    access_type = _get_upload_access_type(data)

    for index, item in enumerate(_get_shared_with_entries(data), start=1):
        if not isinstance(item, dict):
            issues.append(
                (
                    "invalid_share_structure",
                    f'shared_with entry {index} must be "all", "c", or an object with access details.',
                )
            )
            continue

        has_access_type_key = "access_type" in item
        raw_access_type = item.get("access_type", "c")
        item_access_type = str(raw_access_type).strip().casefold()

        if has_access_type_key and not item_access_type:
            issues.append(
                (
                    "empty_values",
                    f"shared_with entry {index} has an empty access_type.",
                )
            )
            continue

        if item_access_type not in {"all", "c"}:
            issues.append(
                (
                    "invalid_access",
                    (
                        f'shared_with entry {index} has invalid access_type '
                        f'"{raw_access_type}".'
                    ),
                )
            )
            continue

        has_username_key = SHARE_USERNAME_KEY in item
        username = _get_share_username(item)

        if access_type == "all":
            if has_username_key:
                issues.append(
                    (
                        "public_share_username",
                        (
                            f'shared_with entry {index} cannot include username '
                            'when access_type is "all".'
                        ),
                    )
                )
            continue

        if item_access_type == "all":
            continue

        if not has_username_key:
            continue

        if not username:
            issues.append(
                (
                    "empty_values",
                    f"shared_with entry {index} has an empty username.",
                )
            )
            continue

        share_user = _find_share_user(username)

        if share_user is None:
            issues.append(
                (
                    "unknown_share_user",
                    (
                        f'username "{username}" in shared_with entry {index} '
                        "does not exist."
                    ),
                )
            )
            continue

        if share_user.pk == owner.pk:
            issues.append(
                (
                    "self_share",
                    (
                        f'username "{username}" is the owner.'
                    ),
                )
            )
            continue

        if share_user.pk in seen_user_ids:
            continue

        users.append(share_user)
        seen_user_ids.add(share_user.pk)

    return access_type, users, issues


def _identifier_exists(identifier):
    """
    Return True when an identifier already exists in stored JSON data

    Parameters
    ----------
    identifier : str
        Top-level JSON identifier to check.

    Returns
    -------
    bool
        True when any JSONData row already stores this identifier.
    """
    return JSONData.objects.filter(identifier_query(identifier)).exists()


def _get_data_object_display_title(data_object):
    """
    Return the best display title for one data object
    """
    data = metadata_view(data_object.data)
    return data.get("identifier") or data.get("title") or "Data object"


def _create_shared_data_notification(data_object, actor, recipient):
    """
    Create a notification for one private data share
    """
    if actor.pk == recipient.pk:
        return None

    if data_object.access_type != "c":
        return None

    title = _get_data_object_display_title(data_object)

    return DataNotification.objects.create(
        recipient=recipient,
        actor=actor,
        data_object=data_object,
        notification_type=DataNotification.TYPE_SHARED_DATA,
        message=build_shared_data_notification_message(actor, title),
    )


def _upload_label(value):
    """
    Return a text label that remains printable when an upload has invalid Unicode

    Parameters
    ----------
    value : object
        Uploaded title, identifier, or filename.

    Returns
    -------
    str
        Printable text, or an empty string for a nontext value.
    """
    if not isinstance(value, str):
        return ""
    return value.encode("utf-8", errors="replace").decode("utf-8")


def _prepare_upload_file(objects, owner, file_report, object_depth, saved_identifiers):
    """
    Inspect every object and collect independent issues before saving a file

    Parameters
    ----------
    objects : list
        Unwrapped data objects in their original order.
    owner : User
        User uploading the file.
    file_report : dict
        File feedback to populate with object errors.
    object_depth : int or list of tuple
        Original container depth or exact paths produced by the batch precheck.
    saved_identifiers : set of str
        Identifiers from successfully saved files in this request.

    Yields
    ------
    tuple
        Validation stage, completed object count and total count.

    Returns
    -------
    tuple
        Prepared objects and their reports, indexed by the preview identifier.
    """
    for position, obj in enumerate(objects, start=1):
        title = _assistant_text(field_value(obj, "title"))
        identifier = field_value(obj, "identifier")
        file_report["objects"].append({
            "position": position,
            "title": _upload_label(title).strip(),
            "identifier": _upload_label(identifier) if isinstance(identifier, str) and identifier == identifier.strip() else "",
            "source": _upload_label(field_path(object_depth[position - 1])) if isinstance(object_depth, list) else "",
            "issues": {},
        })

    seen_identifiers = set()
    prepared_objects = []
    prepared_reports = {}
    for completed, (obj, object_report) in enumerate(zip(objects, file_report["objects"])):
        yield "validating", completed, len(objects)
        valid_objects, errors = validate_json([obj], detailed=True)
        for error in errors:
            _add_upload_issue(object_report["issues"], error["category"], error["message"], fields=error["fields"])
        depth = len(object_depth[completed]) if isinstance(object_depth, list) else object_depth
        content_error = False
        size_bytes = 0
        try:
            validate_json_depth(obj, initial_depth=depth)
            size_bytes = canonical_json_size(obj)
        except UploadResourceLimitError as error:
            _add_upload_issue(object_report["issues"], error.category, str(error))
            content_error = True
        if not isinstance(obj, dict):
            continue

        access_type, shared_users = "c", []
        try:
            if content_error:
                shared_with = field_value(obj, "shared_with", [])
                validate_json_depth(shared_with, initial_depth=depth + 1)
                canonical_json_size(shared_with)
            access_type, shared_users, access_issues = _resolve_upload_access_metadata(obj, owner)
            if any(category == "invalid_share_structure" for category, _ in access_issues):
                structure = object_report["issues"].get("invalid_structure")
                if structure:
                    structure["fields"] = [field for field in structure["fields"] if not field.startswith("shared_with[")]
                    if not structure["fields"]:
                        object_report["issues"].pop("invalid_structure")
            for category, issue in access_issues:
                _add_upload_issue(object_report["issues"], category, issue)
        except UploadResourceLimitError as error:
            if error.category not in object_report["issues"]:
                _add_upload_issue(object_report["issues"], error.category, str(error))

        identifier = field_value(obj, "identifier")
        supplied = (
            isinstance(identifier, str) and bool(identifier.strip())
            and identifier == identifier.strip() and _upload_label(identifier) == identifier
        )
        if not supplied:
            if content_error or not valid_objects:
                continue
            identifier = generate_data_identifier(obj)
            set_field_value(obj, "identifier", identifier)
            size_bytes = canonical_json_size(obj)

        if identifier in seen_identifiers or identifier in saved_identifiers:
            _add_upload_issue(
                object_report["issues"], "duplicate_identifier",
                f'Identifier "{identifier}" is used more than once in this upload.',
            )
        elif _identifier_exists(identifier):
            _add_upload_issue(
                object_report["issues"], "duplicate_identifier",
                f'Identifier "{identifier}" already exists.',
            )

        seen_identifiers.add(identifier)
        candidate = PreparedJSONData(
            data=obj, access_type=access_type, shared_users=tuple(shared_users),
            size_bytes=size_bytes,
        )
        if not object_report["issues"]:
            prepared_objects.append(candidate)
            prepared_reports[identifier] = object_report

    yield "validating", len(objects), len(objects)
    return prepared_objects, prepared_reports


def _inspect_upload_file(uploaded_file, file_report):
    """
    Count one file's objects without retaining its parsed data for later files

    Request limits need the total object count before any save. Parsing in
    this function releases each file's data when its inspection returns.

    Parameters
    ----------
    uploaded_file : UploadedFile
        File to inspect before processing the submission.
    file_report : dict
        File report receiving syntax, structure, or resource errors.

    Returns
    -------
    tuple or None
        Object count and original record paths, or None for an unreadable
        or empty file.
    """
    try:
        validate_upload_files([uploaded_file])
        payload = json.load(uploaded_file)
    except UploadResourceLimitError as error:
        _add_upload_issue(file_report["issues"], error.category, str(error))
        return None
    except RecursionError:
        _add_upload_issue(
            file_report["issues"], "json_depth",
            "Uploaded JSON exceeds the maximum container depth.",
        )
        return None
    except ValueError:
        _add_upload_issue(file_report["issues"], "invalid_file", "This file could not be read as JSON.")
        return None

    if not isinstance(payload, (dict, list)):
        _add_upload_issue(
            file_report["issues"], "invalid_structure",
            "This file does not contain a data object or a list of data objects.",
        )
        return None

    try:
        validate_json_depth(payload)
        canonical_json_size(payload)
    except UploadResourceLimitError as error:
        _add_upload_issue(file_report["issues"], error.category, str(error))
    paths = object_paths(payload)
    if not paths:
        _add_upload_issue(file_report["issues"], "empty_file", "This file contains no data objects.")
        return None
    return len(paths), paths


def _process_upload_file(
    owner, file_report, uploaded_file, object_depth, saved_identifiers,
    progress=None, on_saved=None,
):
    """
    Validate one complete file and record the outcome of its atomic save

    Invalid files retain their grouped issues. Only committed records reserve
    identifiers for the next file in the submission.

    Parameters
    ----------
    owner : User
        Authenticated uploader.
    file_report : dict
        File status and grouped issues to update.
    uploaded_file : UploadedFile
        Inspected file to read again for validation and saving.
    object_depth : int or list of tuple
        Original container depth or exact inspected record paths.
    saved_identifiers : set of str
        Identifiers committed earlier in this submission.
    progress : callable, optional
        Observer receiving parsing, validation and saving progress.
    on_saved : callable, optional
        Persist the successful file report inside the data save transaction.
        Failure to record this outcome also rolls back the data and notifications.
    """
    return consume_upload_progress(
        _iter_process_upload_file(owner, file_report, uploaded_file, object_depth,
                                  saved_identifiers, on_saved=on_saved),
        progress,
    )


def _iter_process_upload_file(owner, file_report, uploaded_file, object_depth,
                              saved_identifiers, on_saved=None):
    """
    Yield real object progress while preserving the file's atomic save

    Parameters
    ----------
    owner : User
        Authenticated uploader.
    file_report : dict
        File status and grouped issues to update.
    uploaded_file : UploadedFile
        Inspected file to read again for validation and saving.
    object_depth : int or list of tuple
        Original container depth or inspected record paths.
    saved_identifiers : set of str
        Identifiers committed by previous files.
    on_saved : callable, optional
        Persist the successful file report inside the save transaction.

    Yields
    ------
    tuple
        Stage, completed object count and total count, or None while parsing.
    """
    yield "parsing", 0, None
    uploaded_file.seek(0)
    payload = json.load(uploaded_file)
    if isinstance(object_depth, list):
        objects = objects_at_paths(payload, object_depth)
    elif object_depth == 0:
        objects = [payload]
    elif object_depth == 1:
        objects = payload
    else:
        objects = payload["data"]
    prepared_objects, prepared_object_reports = yield from _prepare_upload_file(
        objects, owner, file_report, object_depth, saved_identifiers,
    )
    if file_report["issues"] or any(obj["issues"] for obj in file_report["objects"]):
        return

    try:
        yield "saving", 0, len(objects)
        with transaction.atomic():
            saved_objects = yield from iter_save_prepared_json_data(owner, prepared_objects)
            if on_saved is not None:
                on_saved(dict(file_report, status="uploaded", saved_count=len(saved_objects)))
    except UploadIdentifierConflict as error:
        for identifier in error.identifiers:
            object_report = prepared_object_reports[identifier]
            _add_upload_issue(
                object_report["issues"], "duplicate_identifier",
                f'Identifier "{identifier}" already exists.',
            )
        return
    except UploadQuotaExceeded as error:
        _add_upload_issue(file_report["issues"], "storage_limit", str(error))
        return
    except UploadResourceLimitError as error:
        _add_upload_issue(file_report["issues"], error.category, str(error))
        return
    except (DatabaseError, ObjectStorageError):
        _add_upload_issue(file_report["issues"], "save_error", "The service could not save this file.")
        return

    file_report["status"] = "uploaded"
    file_report["saved_count"] = len(saved_objects)
    for data_object in saved_objects:
        saved_identifiers.add(field_value(data_object.data, "identifier"))


def _upload_progress(upload_files, parsed_files, owner):
    """
    Process files in order and yield actual object counts and committed results

    Both ordinary form posts and streaming responses consume this iterator.
    The final event contains escaped feedback without changing the session.

    Parameters
    ----------
    upload_files : list of dict
        Reports for all selected files, including files that could not be parsed.
    parsed_files : dict
        File indexes mapped to uploaded files and inspected record paths.
    owner : User
        Authenticated uploader.

    Yields
    ------
    dict
        A file start, object count, confirmed result or completed submission report.
    """
    saved_identifiers = set()
    for index, file_report in enumerate(upload_files):
        yield {"type": "file_start", "index": index}
        if index in parsed_files:
            uploaded_file, object_depth = parsed_files.pop(index)
            with closing(_iter_process_upload_file(
                owner, file_report, uploaded_file, object_depth, saved_identifiers,
            )) as processing:
                for stage, completed, total in processing:
                    yield {"type": "file_progress", "index": index, "stage": stage,
                           "completed": completed, "total": total}
        yield {
            "type": "file_result", "index": index,
            "status": file_report["status"], "saved_count": file_report["saved_count"],
        }

    uploaded_count = sum(file["status"] == "uploaded" for file in upload_files)
    failed_count = len(upload_files) - uploaded_count
    if failed_count:
        summary = f"Upload finished: {uploaded_count} file(s) uploaded, {failed_count} file(s) failed."
        level = "warning" if uploaded_count else "error"
    else:
        saved_count = sum(file["saved_count"] for file in upload_files)
        summary = f"Upload successful: {saved_count} data object(s) saved from {uploaded_count} file(s)."
        level = "success"
    reports = _get_upload_issue_messages(upload_files)
    yield {
        "type": "complete", "summary": summary, "level": level,
        "report_html": reports[0] if reports else "",
    }


def _stream_upload_progress(events, include_object_progress=False):
    """
    Encode each real upload event as one newline delimited JSON record

    Parameters
    ----------
    events : iterator of dict
        File processing events followed by the final report.
    include_object_progress : bool, optional
        Send object events only to clients that explicitly support them.

    Yields
    ------
    str
        One JSON event ready for the streaming response.
    """
    with closing(events):
        for event in events:
            if include_object_progress or event["type"] != "file_progress":
                yield json.dumps(event) + "\n"


@login_required
def upload_json_view(request):
    """
    Check every uploaded file and save only files whose objects all pass

    Check request resource limits before saving anything. Each file uses its
    own transaction, and failures do not stop checking the remaining files.

    Parameters
    ----------
    request : HttpRequest
        Incoming HTTP request

    Returns
    -------
    HttpResponse or StreamingHttpResponse
        Ordinary form results or live progress for a supporting browser.
    """
    stream_requested = request.headers.get("Accept") == "application/x-ndjson"
    if request.method == "POST":
        try:
            decision = consume_rate_limit("upload", str(request.user.pk))
        except DatabaseError:
            return HttpResponse("Service unavailable.", status=503)

        if not decision.allowed:
            response = HttpResponse("Too many requests.", status=429)
            response["Retry-After"] = str(decision.retry_after_seconds)
            return response

        form = JSONUploadForm(request.POST, request.FILES)

        if form.is_valid():
            uploaded_files = form.cleaned_data["file"]
            upload_files = []
            parsed_files = {}
            raw_object_count = 0

            try:
                validate_upload_files(uploaded_files, check_file_sizes=False)

                for index, uploaded_file in enumerate(uploaded_files):
                    file_name = _upload_label(uploaded_file.name) or "Uploaded file"
                    file_report = {
                        "name": file_name, "issues": {}, "objects": [],
                        "status": "failed", "saved_count": 0,
                    }
                    upload_files.append(file_report)
                    inspection = _inspect_upload_file(uploaded_file, file_report)
                    if inspection is None:
                        continue
                    object_count, object_depth = inspection
                    raw_object_count += object_count
                    if raw_object_count > settings.PILOT_MAX_UPLOAD_OBJECTS:
                        raise UploadResourceLimitError(
                            "The upload exceeds the maximum number of JSON data objects."
                        )
                    parsed_files[index] = (uploaded_file, object_depth)

            except UploadResourceLimitError as error:
                if stream_requested:
                    return JsonResponse({"error": str(error)}, status=400)
                messages.error(request, "Upload failed.")
                messages.error(request, str(error))
                return render(request, "pages/upload.html", {"form": form})

            events = _upload_progress(upload_files, parsed_files, request.user)
            if stream_requested:
                return StreamingHttpResponse(
                    _stream_upload_progress(
                        events, include_object_progress=request.headers.get("X-Upload-Progress") == "objects",
                    ),
                    content_type="application/x-ndjson",
                    headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
                )

            for event in events:
                if event["type"] == "complete":
                    add_message = getattr(messages, event["level"])
                    add_message(request, event["summary"])
                    if event["report_html"]:
                        add_message(request, event["report_html"])
            return redirect("upload_json")

        if stream_requested:
            errors = []
            for field_errors in form.errors.values():
                errors.extend(str(error) for error in field_errors)
            return JsonResponse({"error": " ".join(errors)}, status=400)
    else:
        form = JSONUploadForm()

    return render(request, "pages/upload.html", {"form": form})


def _format_summary_value(value):
    """
    Convert a JSON value into a short display string
    """
    if value is None or value == "" or value == []:
        return "-"

    if isinstance(value, list):
        formatted_items = []
        for item in value[:3]:
            if isinstance(item, dict):
                formatted_items.append(
                    item.get("name")
                    or item.get("creator_name")
                    or item.get("author")
                    or str(item)
                )
            else:
                formatted_items.append(str(item))

        text = ", ".join(formatted_items)
        if len(value) > 3:
            text += " ..."
        return text

    if isinstance(value, dict):
        return value.get("name") or value.get("identifier") or str(value)

    return str(value)


def _build_summary_fields(data):
    """
    Build the summary field list for the accordion preview
    """
    summary_config = [
        ("Identifier", "identifier"),
        ("Creator", "creator"),
        ("Created Date", "date"),
        ("Software", "software"),
        ("Keywords", "keywords"),
    ]

    fields = []
    for label, key in summary_config:
        raw_value = data.get(key)

        if label == "Keywords":
            if isinstance(raw_value, list):
                tags = [str(item).strip() for item in raw_value if str(item).strip()]
            elif raw_value:
                tags = [item.strip() for item in str(raw_value).split(",") if item.strip()]
            else:
                tags = []

            fields.append(
                {
                    "label": label,
                    "value": tags,
                    "type": "keywords",
                }
            )
        else:
            if key in data:
                fields.append(
                    {
                        "label": label,
                        "value": _format_summary_value(raw_value),
                    }
                )

    return fields[:6]



def _normalize_search_value(value):
    """
    Convert nested JSON values into searchable text

    Include current phase names alongside existing preferred labels while
    preserving the fallback that searches other stored values.

    Parameters
    ----------
    value : object
        Metadata selected by a common search filter.

    Returns
    -------
    str
        Searchable text from the supplied metadata.
    """
    if value is None or value == "" or value == []:
        return ""

    if isinstance(value, str):
        return value.strip()

    if _is_number_value(value):
        return str(value)

    if isinstance(value, list):
        parts = [_normalize_search_value(item) for item in value]
        return " ".join(part for part in parts if part)

    if isinstance(value, dict):
        preferred_keys = (
            "name",
            "creator_name",
            "author",
            "identifier",
            "title",
            "label",
            "value",
        )

        parts = []
        for key in preferred_keys:
            if key in value:
                text = _normalize_search_value(value.get(key))
                if text:
                    parts.append(text)

        if parts:
            phase_name = _normalize_search_value(value.get("phase_name"))
            if phase_name:
                parts.insert(0, phase_name)
        else:
            parts = [_normalize_search_value(item) for item in value.values()]

        return " ".join(part for part in parts if part)

    return str(value)


def _split_keyword_terms(keyword):
    """
    Split the basic search keyword into required terms
    """
    return [term for term in keyword.casefold().split() if term]


def _is_meaningful_search_string(value):
    """
    Return True when a string is useful for basic search
    """
    text = str(value).strip()

    if not text:
        return False

    if text.replace(".", "", 1).replace("-", "", 1).isdigit():
        return False

    return True


def _is_technical_search_key(key):
    """
    Return True for JSON keys that should not feed basic search
    """
    return str(key).strip().casefold() in {
        "$schema",
        "input_path",
        "results_path",
    }


def _is_identifier_search_key(key):
    """
    Return True for keys whose values are meaningful identifiers
    """
    normalized_key = str(key).strip().casefold()
    return normalized_key == "identifier" or normalized_key.endswith("_id")


def _collect_basic_search_values(value, key=""):
    """
    Collect meaningful text values from JSON while skipping numeric-only data

    Parameters
    ----------
    value : object
        JSON value or container to inspect.
    key : str, optional
        Parent field name used to identify technical fields and identifiers.

    Returns
    -------
    list
        Meaningful values included in the basic keyword search.
    """
    if _is_technical_search_key(key):
        return []

    if value is None or value == "":
        return []

    if isinstance(value, str):
        if _is_identifier_search_key(key):
            return [value.strip()] if value.strip() else []

        return [value.strip()] if _is_meaningful_search_string(value) else []

    if _is_number_value(value):
        if _is_identifier_search_key(key):
            return [str(value)]

        return []

    if isinstance(value, list):
        if value and all(type(item) in (int, float) or _is_number_value(item) for item in value):
            return []

        values = []
        for item in value:
            values.extend(_collect_basic_search_values(item, key=key))
        return values

    if isinstance(value, dict):
        values = []
        for child_key, item in value.items():
            values.extend(_collect_basic_search_values(item, key=child_key))
        return values

    return [str(value)] if _is_meaningful_search_string(value) else []


def _assistant_text(value):
    """
    Return compact text for assistant answers

    Parameters
    ----------
    value : object
        Value from JSON metadata.

    Returns
    -------
    str
        Human-readable text.
    """
    text = _format_summary_value(value)
    return "" if text == "-" else text


def _assistant_phase_names(data):
    """
    Return phase names from one JSON data object

    Prefer the current schema's phase_name while retaining legacy name fields.

    Parameters
    ----------
    data : dict
        Parsed JSON data object.

    Returns
    -------
    list
        Phase labels found in the data.
    """
    phases = data.get("phase", [])
    names = []

    if isinstance(phases, dict):
        phases = [phases]

    if isinstance(phases, list):
        for phase in phases:
            if isinstance(phase, dict):
                phase_name = phase.get("phase_name")
                if isinstance(phase_name, str):
                    phase_name = phase_name.strip()
                name = (
                    phase_name
                    or phase.get("phase_identifier")
                    or phase.get("name")
                    or phase.get("identifier")
                )
                if name:
                    for label in name if isinstance(name, list) else [name]:
                        text = _assistant_text(label)
                        if text:
                            names.append(text)
            elif phase:
                names.append(str(phase))
    elif phases:
        names.append(str(phases))

    return names


def _assistant_access_summary(obj):
    """
    Return the assistant access summary for one object

    Parameters
    ----------
    obj : JSONData
        Data object to inspect.

    Returns
    -------
    str
        Access summary.
    """
    if obj.access_type == "all":
        return "Access: Public. Other users can find this object through Search."

    shared_count = obj.shared_users.count()

    if shared_count:
        return (
            "Access: Private and shared. The owner can always view it, and "
            f"{shared_count} explicitly shared user(s) can also view it."
        )

    return "Access: Private. Only the owner can view it."


def _assistant_mechanical_bc_summary(data):
    """
    Return a compact mechanical boundary condition summary

    Parameters
    ----------
    data : dict
        Parsed JSON data object.

    Returns
    -------
    str
        Boundary condition summary.
    """
    items = _build_mechanical_bc_items(data)

    if not items:
        return "I did not find usable mechanical_BC data in this object."

    defined_items = [item for item in items if item.get("is_defined") is not False]
    lines = [f"Mechanical boundary conditions: {len(defined_items)} supplied condition(s)."]

    for item in defined_items:
        vertex = item.get("vertex", "")

        if item.get("is_tensor_load"):
            lines.append(f"Whole cube {item['loading_type']} tensor ({item.get('loading_mode') or 'mode unspecified'}).")
            for index, load in enumerate(item.get("tensor_loads", []), start=1):
                lines.append(f"Entry {index}: {load['summary']}.")
            continue

        axes = []

        for axis in item.get("axes", []):
            direction = axis.get("direction", "")
            status = axis.get("status", "")

            if status == "loaded":
                label = f"{direction} loaded"
                if axis.get("load_summary"):
                    label = f"{label} ({axis['load_summary']})"
                axes.append(label)
            elif status == "fixed":
                axes.append(f"{direction} fixed")
        lines.append(f"{vertex}: {'; '.join(axes) or 'No fixed or loaded axes specified'}.")

    return "\n".join(lines)


def _assistant_plot_summary(data):
    """
    Return a summary of plot-ready variables

    Parameters
    ----------
    data : dict
        Parsed JSON data object.

    Returns
    -------
    str
        Plot guidance.
    """
    variables = _extract_plot_variables(data, units=data.get("units", {}))

    if not variables:
        return "I did not find plot-ready numeric arrays in this object."

    stress_variables = [
        variable for variable in variables
        if "stress" in variable.get("key", "").casefold()
    ]
    strain_variables = [
        variable for variable in variables
        if "strain" in variable.get("key", "").casefold()
    ]

    lines = [f"I found {len(variables)} plot-ready numeric variable(s)."]

    if stress_variables and strain_variables:
        lines.append(
            "A natural first plot is a stress component against the matching "
            "strain component, for example stress_11 vs strain_11 if both are present."
        )
    else:
        examples = [variable.get("short_label", "") for variable in variables[:4]]
        examples = [example for example in examples if example]

        if examples:
            lines.append(f"Examples: {', '.join(examples)}.")

    return "\n".join(lines)


def _assistant_object_overview(obj):
    """
    Return a compact overview for one accessible data object

    Parameters
    ----------
    obj : JSONData
        Data object to summarize.

    Returns
    -------
    str
        Object summary.
    """
    data = metadata_view(obj.data)
    title = _assistant_text(data.get("title")) or "Untitled data object"
    identifier = _assistant_text(data.get("identifier")) or "No identifier"
    software = _assistant_text(data.get("software")) or "Software not specified"
    phases = _assistant_phase_names(data)

    lines = [
        f"{title}",
        f"Identifier: {identifier}",
        f"Software: {software}",
    ]

    if phases:
        lines.append(f"Phase: {', '.join(phases)}")

    lines.append(_assistant_access_summary(obj))
    return "\n".join(lines)


def _build_assistant_answer(question, page, obj=None, context=None):
    """
    Build a prepared help response using an already authorized object

    Parameters
    ----------
    question : str
        User question or selected help topic.
    page : str
        Current page context retained for request compatibility.
    obj : JSONData, optional
        Data object authorized by the requesting view.
    context : dict, optional
        Verified previous topic and clarification choices.

    Returns
    -------
    dict
        Answer, suggested questions and trusted navigation links.
    """
    reply = help_reply(question, has_object=obj is not None, context=context)
    action = reply.pop("object_action", None)
    if not action:
        return reply

    data = metadata_view(obj.data)
    if action == "summary":
        reply["answer"] = _assistant_object_overview(obj)
    elif action == "phase":
        phases = _assistant_phase_names(data)
        reply["answer"] = (
            "Phase information: " + ", ".join(phases) + "."
            if phases else "I did not find phase information in this object."
        )
    elif action == "software":
        software = _assistant_text(data.get("software"))
        version = _assistant_text(data.get("software_version"))
        reply["answer"] = (
            f"Software: {software}{' ' + version if version else ''}."
            if software else "Software is not specified in this object."
        )
    elif action == "boundary":
        reply["answer"] = _assistant_mechanical_bc_summary(data)
    elif action == "plots":
        reply["answer"] = _assistant_plot_summary(data)
    elif action == "access":
        reply["answer"] = _assistant_access_summary(obj)
    reply["links"] = [{"label": "Open current object", "url": reverse("json_data_detail", args=[obj.pk])}]
    return reply


@login_required
@require_POST
def fair_assistant_ask_view(request):
    """
    Answer a read-only FAIR data assistant question

    Parameters
    ----------
    request : HttpRequest
        AJAX request containing question, page, and optional object_id.

    Returns
    -------
    JsonResponse
        Assistant answer and suggested follow-up prompts.
    """
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid assistant request."}, status=400)

    if not isinstance(payload, dict) or not isinstance(payload.get("question", ""), str):
        return JsonResponse({"error": "Enter a text question for the assistant."}, status=400)

    question = payload.get("question", "").strip()
    page = str(payload.get("page", "search")).strip().casefold()
    object_id = payload.get("object_id")
    token = payload.get("context", "")
    if not isinstance(token, str) or len(token) > 4096:
        return JsonResponse({"error": "Invalid help conversation. Please start a new question."}, status=400)

    if not question:
        return JsonResponse({"error": "Enter a question for the assistant."}, status=400)

    question = question[:ASSISTANT_MAX_QUESTION_LENGTH]
    obj = None

    if object_id:
        try:
            obj = (
                accessible_objects(request.user)
                .select_related("owner")
                .prefetch_related("shared_users")
                .get(pk=int(object_id))
            )
        except (TypeError, ValueError, OverflowError, JSONData.DoesNotExist):
            return JsonResponse({"error": "Data object not found."}, status=404)

        if not _user_can_access_object(obj, request.user):
            return JsonResponse({"error": "Data object not found."}, status=404)

    object_key = obj.pk if obj is not None else None
    context = read_context(token, request.user.pk, object_key)
    reply = _build_assistant_answer(question, page, obj=obj, context=context)
    reply["context"] = sign_context(reply.pop("conversation", {}), request.user.pk, object_key)
    return JsonResponse(reply)


def _build_basic_search_text(obj, access_text, data=None):
    """
    Build basic-search text from meaningful JSON values and ownership metadata

    Parameters
    ----------
    obj : JSONData
        Accessible data object with its owner available.
    access_text : str
        Access description for the current viewer.
    data : dict or None, optional
        Already recognized metadata, reused when supplied.

    Returns
    -------
    str
        Combined text for the whole word matcher.
    """
    if data is None:
        data = metadata_view(obj.data)
    values = _collect_basic_search_values(data)
    values.extend([obj.owner.username, access_text])
    return " ".join(str(value) for value in values if str(value).strip()).casefold()


def _build_search_text(obj, field):
    """
    Build searchable text for one JSON data object
    """
    data = metadata_view(obj.data)
    access_text = "public all shared" if obj.access_type == "all" else "private c"

    field_map = {
        "title": data.get("title", ""),
        "identifier": data.get("identifier", ""),
        "creator": data.get("creator", ""),
        "date": data.get("date", ""),
        "software": data.get("software", ""),
        "keywords": data.get("keywords", ""),
        "access": access_text,
        "all": [
            data.get("title", ""),
            data.get("identifier", ""),
            data.get("creator", ""),
            data.get("date", ""),
            data.get("software", ""),
            data.get("keywords", ""),
            access_text,
        ],
    }

    return _normalize_search_value(field_map.get(field, ""))


def _prepare_list_object(obj, data=None):
    """
    Attach summary fields to one data object

    Parameters
    ----------
    obj : JSONData
        Stored object to prepare for a result list.
    data : dict or None, optional
        Already recognized metadata, reused when supplied.

    Returns
    -------
    JSONData
        Object with readable titles, metadata summaries and access badges.
    """
    if data is None:
        data = metadata_view(obj.data)
    summary_fields = _build_summary_fields(data)
    title = _assistant_text(data.get("title"))
    obj.list_display_name = data.get("identifier") or title or "Object"
    obj.search_display_name = title or data.get("identifier") or "Object"

    access_display = _get_access_display(obj)
    summary_fields.append(
        {
            "label": "Access",
            "value": access_display,
            "badges": _get_access_badges(obj),
            "type": "access",
        }
    )

    obj.summary_fields = summary_fields
    return obj


def _build_data_object_filename(obj):
    """
    Build a compact JSON filename for one data object
    """
    data = metadata_view(obj.data)
    label = str(data.get("identifier") or data.get("title") or f"data_object_{obj.pk}")
    filename = []

    for character in label.strip():
        if character.isalnum() or character in {"-", "_"}:
            filename.append(character)
        else:
            filename.append("_")

    safe_name = "".join(filename).strip("_")[:80]

    if not safe_name:
        safe_name = f"data_object_{obj.pk}"

    return f"{safe_name}.json"


def _object_has_shares(obj):
    """
    Reuse the query's sharing flag when rendering search summaries

    Parameters
    ----------
    obj : JSONData
        Object with an optional has_shared_users query annotation.

    Returns
    -------
    bool
        Whether any user is explicitly listed as a recipient.
    """
    has_shares = getattr(obj, "has_shared_users", None)
    if has_shares is not None:
        return has_shares
    return obj.shared_users.exists()


def _get_access_display(obj):
    """
    Return the access label shown in object summaries

    Parameters
    ----------
    obj : JSONData
        Data object to inspect.

    Returns
    -------
    str
        Public, Shared, or Private.
    """
    if obj.access_type == "all":
        return "Public"

    if _object_has_shares(obj):
        return "Shared"

    return "Private"


def _get_access_badges(obj):
    """
    Return access badges shown in object summaries

    Parameters
    ----------
    obj : JSONData
        Data object to inspect.

    Returns
    -------
    list
        Ordered access labels for display.
    """
    if obj.access_type == "all":
        return ["Public"]

    badges = ["Private"]

    if _object_has_shares(obj):
        badges.append("Shared")

    return badges


def _is_shared_with_user(data, user):
    """
    Return True when the JSON object is explicitly shared with the user
    """
    shared_with = data.get("shared_with", [])

    if not isinstance(shared_with, list):
        return False

    username = (user.username or "").strip().casefold()

    for item in shared_with:
        if not isinstance(item, dict):
            continue

        share_username = str(item.get(SHARE_USERNAME_KEY, "")).strip().casefold()
        if username and username == share_username:
            return True

    return False


def _user_can_access_object(obj, user):
    """
    Return True when the user is allowed to access this object
    """
    if obj.owner_id == user.id:
        return True

    if obj.access_type == "all":
        return True

    if obj.shared_users.filter(pk=user.pk).exists():
        return True

    return False


def _user_has_specific_share(obj, user):
    """
    Return True when access comes from a specific share.

    Parameters
    ----------
    obj : JSONData
        Data object to inspect.
    user : User
        Current user.

    Returns
    -------
    bool
        True when the user is not the owner and is explicitly shared.
    """
    if obj.owner_id == user.id:
        return False

    if obj.access_type == "all":
        return False

    if obj.shared_users.filter(pk=user.pk).exists():
        return True

    return False


def _find_share_user(identifier):
    """
    Find a user by username

    Parameters
    ----------
    identifier : str
        Username to look up.

    Returns
    -------
    User or None
        Matching user, when one exists.
    """
    value = (identifier or "").strip()

    if not value:
        return None

    return User.objects.filter(username__iexact=value).first()


def _list_records(queryset):
    """Read one authorized record at a time without retaining its decoded arrays"""
    shares = JSONData.shared_users.through.objects.filter(jsondata_id=OuterRef("pk"))
    rows = queryset.select_related("owner").defer("collection_summary").annotate(has_shared_users=Exists(shares))
    for obj in rows.iterator(chunk_size=1):
        yield obj
        # A later explicit data access can reload the complete object.
        obj.__dict__.pop("data", None)


@login_required
def json_data_list_view(request):
    """
    Display and filter uploaded JSON data objects for the current user

    Dropdown choices and counts are derived only from the owner's uploads.

    Parameters
    ----------
    request : HttpRequest
        Authenticated request with optional metadata filter values.

    Returns
    -------
    HttpResponse
        Owned records matching every selected dropdown.
    """
    data_objects = _list_records(
        JSONData.objects.filter(owner=request.user).order_by("-uploaded_at", "-pk"),
    )
    filtered = filter_my_data_objects(data_objects, request.GET, prepare=_prepare_list_object)

    context = {
        **filtered,
        "segment": "data_list",
        "page_title": "My Data",
        "page_heading": "My Data",
        "breadcrumb_label": "My Data",
        "card_title": "My Uploaded Data Objects",
        "empty_message": (
            "No data objects match these filters. Clear filters to see all your uploads."
            if filtered["has_active_filters"] else "No uploaded data found"
        ),
        "show_delete": True,
        "show_bulk_export": True,
    }
    context.update(navigation_context(request))
    return render(request, "pages/data_list.html", context)


@login_required
@require_POST
def export_selected_my_data_objects_view(request):
    """
    Export selected data objects owned by the current user
    """
    selected_ids = request.POST.getlist("selected_objects")
    exported_objects = []

    for raw_id in selected_ids:
        try:
            object_id = int(raw_id)
        except (TypeError, ValueError):
            continue

        try:
            obj = JSONData.objects.get(pk=object_id, owner=request.user)
        except JSONData.DoesNotExist:
            continue

        exported_objects.append(obj.data or {})

    if not exported_objects:
        messages.error(request, "Select at least one of your data objects to export.")
        return redirect("json_data_list")

    content = json.dumps(exported_objects, indent=2, ensure_ascii=False)
    response = HttpResponse(content, content_type="application/json")
    response["Content-Disposition"] = 'attachment; filename="my_data_objects.json"'
    return response


@login_required
@require_POST
@transaction.atomic
def delete_selected_my_data_objects_view(request):
    """
    Delete selected data objects owned by the current user

    Lock records in a stable order before collecting their dependent rows.

    Parameters
    ----------
    request : HttpRequest
        POST containing selected object identifiers.

    Returns
    -------
    HttpResponse
        Redirect to My Data with the actual deletion result.
    """
    selected_ids = request.POST.getlist("selected_objects")
    object_ids = []

    for raw_id in selected_ids:
        try:
            object_ids.append(int(raw_id))
        except (TypeError, ValueError):
            continue

    if not object_ids:
        messages.error(request, "Select at least one of your data objects to delete.")
        return redirect("json_data_list")

    data_objects = JSONData.objects.filter(pk__in=object_ids, owner=request.user)
    locked_ids = list(data_objects.select_for_update().order_by("pk").values_list("pk", flat=True))
    deleted_count = len(locked_ids)

    if deleted_count == 0:
        messages.error(request, "Select at least one of your data objects to delete.")
        return redirect("json_data_list")

    data_objects.filter(pk__in=locked_ids).delete()
    messages.success(request, f"Deleted {deleted_count} data object(s).")
    return redirect("json_data_list")


def _get_shared_with_me_objects(user):
    """
    Return prepared data objects explicitly shared with one user
    """
    data_objects = (
        JSONData.objects
        .filter(shared_users=user, access_type="c")
        .exclude(owner=user)
        .order_by("-uploaded_at")
    )

    return [_prepare_list_object(obj) for obj in _list_records(data_objects)]


def _get_share_events(user):
    """
    Return share events created by one user
    """
    return with_object_labels(
        DataNotification.objects
        .filter(
            actor=user,
            notification_type=DataNotification.TYPE_SHARED_DATA,
        )
        .select_related("recipient", "data_object", "data_object__owner")
        .order_by("-created_at"),
        prefix="data_object__",
    )


@login_required
def share_view(request):
    """
    Display incoming and outgoing sharing information
    """
    context = {
        "segment": "share",
        "shared_with_me_objects": _get_shared_with_me_objects(request.user),
        "share_events": _get_share_events(request.user),
    }
    return render(request, "pages/share.html", context)


@login_required
def shared_with_me_view(request):
    """
    Redirect old Shared with Me links to the unified Share page
    """
    return redirect("share")


@login_required
def sharing_history_view(request):
    """
    Redirect old sharing history links to the unified Share page
    """
    return redirect("share")


@login_required
def notification_list_view(request):
    """
    Display notifications for the signed-in user
    """
    notifications = with_object_labels(
        DataNotification.objects
        .filter(recipient=request.user)
        .select_related("actor", "data_object", "data_object__owner")
        .order_by("is_read", "-created_at"),
        prefix="data_object__",
    )

    context = {
        "segment": "notifications",
        "notifications": notifications,
        "unread_count": notifications.filter(is_read=False).count(),
    }
    return render(request, "pages/notifications.html", context)


@login_required
def notification_open_view(request, pk):
    """
    Mark one notification read and open its data object
    """
    notification = get_object_or_404(
        DataNotification.objects.select_related("data_object").defer("data_object__data", "data_object__hdf5_payload"),
        pk=pk,
        recipient=request.user,
    )

    if not _user_can_access_object(notification.data_object, request.user):
        raise Http404("Data object not found")

    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read"])

    return redirect("json_data_detail", pk=notification.data_object_id)


@login_required
@require_POST
def notification_mark_all_read_view(request):
    """
    Mark all notifications read for the signed-in user
    """
    DataNotification.objects.filter(
        recipient=request.user,
        is_read=False,
    ).update(is_read=True)

    messages.success(request, "All notifications marked as read.")
    return redirect("notification_list")


@login_required
def search_view(request):
    """
    Search accessible records using common metadata and optional field conditions

    Preset data fields are available independently of uploaded records. Results
    respect access permissions, and invalid conditions never broaden a search.
    Text queries require every whole word, ignoring order and case. Public
    matches appear first, with the newest uploads first in each group.

    Parameters
    ----------
    request : HttpRequest
        Authenticated request containing optional search parameters.

    Returns
    -------
    HttpResponse
        Search form, preset field choices, matching accessible records, and count.
    """
    keyword = request.GET.get("keyword", "").strip()
    title = request.GET.get("title", "").strip()
    identifier = request.GET.get("identifier", "").strip()
    creator = request.GET.get("creator", "").strip()
    software = request.GET.get("software", "").strip()
    phase = request.GET.get("phase", "").strip()
    keywords_value = request.GET.get("keywords", "").strip()
    owner_name = request.GET.get("owner", "").strip()
    access = request.GET.get("access", "").strip()

    if access not in {"public", "my_private", "my_data", "shared_with_me"}:
        access = ""

    condition_rows, conditions, search_errors = parse_conditions(request.GET)
    has_advanced_conditions = any(
        [
            title,
            identifier,
            creator,
            software,
            phase,
            keywords_value,
            owner_name,
            access,
            condition_rows,
            search_errors,
        ]
    )
    search_performed = bool(keyword or has_advanced_conditions)
    advanced_open = has_advanced_conditions or request.GET.get("advanced") == "1"
    keyword_terms = _split_keyword_terms(keyword)
    common_queries = {
        "title": title,
        "identifier": identifier,
        "creator": creator,
        "software": software,
        "phase": phase,
        "keywords": keywords_value,
        "owner": owner_name,
    }
    common_terms = {
        key: _split_keyword_terms(value) for key, value in common_queries.items()
    }

    filtered_objects = []
    shares = JSONData.shared_users.through.objects.filter(jsondata_id=OuterRef("pk"))
    data_objects = (
        JSONData.objects
        .annotate(
            has_shared_users=Exists(shares),
            shared_with_viewer=Exists(shares.filter(user_id=request.user.pk)),
        )
        .filter(Q(owner=request.user) | Q(access_type="all") | Q(shared_with_viewer=True))
        .select_related("owner")
        .order_by("-uploaded_at", "-pk")
    )
    if access == "public":
        data_objects = data_objects.filter(access_type="all")
    elif access == "my_data":
        data_objects = data_objects.filter(owner=request.user)
    elif access == "my_private":
        data_objects = data_objects.filter(owner=request.user, access_type="c")
    elif access == "shared_with_me":
        data_objects = data_objects.filter(shared_with_viewer=True).exclude(owner=request.user).exclude(access_type="all")
    if not search_performed or search_errors:
        data_objects = data_objects.none()

    for obj in data_objects.iterator(chunk_size=1):
        data = metadata_view(obj.data)
        try:
            specifically_shared = (
                obj.owner_id != request.user.id
                and obj.access_type != "all"
                and obj.shared_with_viewer
            )

            if keyword_terms:
                if specifically_shared:
                    access_text = "shared with me"
                elif obj.owner_id == request.user.id and obj.access_type == "c":
                    access_text = "my private"
                elif obj.access_type == "all":
                    access_text = "public"
                else:
                    access_text = "shared"
                full_text = _build_basic_search_text(obj, access_text, data=data)
                if not matches_whole_words((full_text,), keyword_terms):
                    continue

            common_match = True
            for field, terms in common_terms.items():
                if not terms:
                    continue
                if field == "owner":
                    value = obj.owner.username
                elif field == "creator":
                    value = [data.get("creator"), data.get("creator_affiliation")]
                else:
                    value = data.get(field)
                text = _normalize_search_value(value)
                if not matches_whole_words((text,), terms):
                    common_match = False
                    break
            if not common_match or not matches_conditions(obj.data, conditions):
                continue

            filtered_objects.append(_prepare_list_object(obj, data=data))
        finally:
            # keep only the identifier after building or skipping this result
            obj.data = {"identifier": data.get("identifier")}

    filtered_objects.sort(key=lambda obj: obj.access_type != "all")

    field_options = [get_field_option(value) for value, label in DATA_FIELD_CHOICES]
    option_labels = {option["value"]: option["label"] for option in field_options}
    for row in condition_rows:
        field = row["field"]
        if field in DATA_FIELD_TYPES and field not in option_labels:
            option = get_field_option(field)
            field_options.append(option)
            option_labels[field] = option["label"]
    operator_labels = dict(OPERATOR_CHOICES)
    option_defaults = {option["value"]: option["default_operator"] for option in field_options}
    if not condition_rows:
        condition_rows = [{"field": "", "operator": "words", "value": "", "value_to": ""}]
    for row in condition_rows:
        row["field_available"] = row["field"] in option_labels
        row["field_label"] = option_labels.get(row["field"], row["field"])
        row["boolean_value"] = DATA_FIELD_TYPES.get(row["field"]) == "boolean"
        row["unit"] = "K" if row["field"] == "global_temperature" else ""
        allowed_operators = get_field_operators(row["field"])
        text_preset = option_defaults.get(row["field"]) == "words"
        row["simple_text"] = text_preset and row["operator"] == "words"
        if text_preset:
            allowed_operators = tuple(
                value for value in allowed_operators if value in {"words", row["operator"]}
            )
        elif not row["field"]:
            allowed_operators = ("words", "eq", "gt", "gte", "lt", "lte", "between")
        row["operator_choices"] = [
            (value, label) for value, label in OPERATOR_CHOICES
            if value in allowed_operators
        ]
        row["operator_available"] = row["operator"] in allowed_operators
        row["operator_label"] = operator_labels.get(row["operator"], row["operator"] or "Choose a comparison")
        row["array_numeric"] = (
            DATA_FIELD_TYPES.get(row["field"]) == "array"
            and row["operator"] not in {"contains", "exact"}
            and row["operator_available"]
        )

    context = {
        "segment": "search",
        "data_objects": filtered_objects,
        "result_count": len(filtered_objects),
        "search_performed": search_performed,
        "keyword": keyword,
        "title": title,
        "identifier": identifier,
        "creator": creator,
        "software": software,
        "phase": phase,
        "keywords_value": keywords_value,
        "owner_name": owner_name,
        "access": access,
        "advanced_open": advanced_open,
        "condition_rows": condition_rows,
        "field_options": field_options,
        "operator_choices": OPERATOR_CHOICES,
        "search_errors": search_errors,
        "max_conditions": MAX_CONDITIONS,
    }
    context.update(navigation_context(request))
    return render(request, "pages/search.html", context)


@login_required
def search_live_data_objects_view(request):
    """
    Return the latest public data objects for the live activity feed

    Private objects are excluded even when the current user can access them.

    Parameters
    ----------
    request : HttpRequest
        Incoming AJAX request.

    Returns
    -------
    JsonResponse
        Summaries of the twenty most recent public objects and total public count.
    """
    data_objects = (
        JSONData.objects
        .filter(access_type="all")
        .select_related("owner")
        .order_by("-uploaded_at", "-pk")
    )
    total_count = data_objects.count()

    objects = []

    for obj in with_object_labels(data_objects)[:20]:
        data = metadata_view(obj.object_labels)
        uploaded_at = timezone.localtime(obj.uploaded_at)
        display_name = _assistant_text(data.get("title")) or str(data.get("identifier") or "Object")
        identifier = str(data.get("identifier") or "")

        objects.append(
            {
                "id": obj.id,
                "display_name": display_name,
                "identifier": identifier,
                "owner": obj.owner.username,
                "access": _get_access_display(obj),
                "access_badges": _get_access_badges(obj),
                "uploaded_at": uploaded_at.strftime("%Y-%m-%d %H:%M"),
                "detail_url": reverse("json_data_detail", args=[obj.pk]),
            }
        )

    return JsonResponse({"objects": objects, "total_count": total_count})


@login_required
@require_POST
def export_selected_search_results_view(request):
    """
    Export selected accessible data objects as a JSON file
    """
    selected_ids = request.POST.getlist("selected_objects")
    exported_objects = []

    for raw_id in selected_ids:
        try:
            object_id = int(raw_id)
        except (TypeError, ValueError):
            continue

        try:
            obj = (
                accessible_objects(request.user)
                .select_related("owner")
                .prefetch_related("shared_users")
                .get(pk=object_id)
            )
        except JSONData.DoesNotExist:
            continue

        if not _user_can_access_object(obj, request.user):
            continue

        exported_objects.append(obj.data or {})

    if not exported_objects:
        messages.error(request, "Select at least one accessible data object to export.")
        return redirect("search")

    content = json.dumps(exported_objects, indent=2, ensure_ascii=False)
    response = HttpResponse(content, content_type="application/json")
    response["Content-Disposition"] = 'attachment; filename="selected_data_objects.json"'
    return response


@login_required
def json_data_export_view(request, pk):
    """
    Export one accessible JSON data object
    """
    obj = get_object_or_404(
        accessible_objects(request.user).select_related("owner").prefetch_related("shared_users"),
        pk=pk,
    )

    if not _user_can_access_object(obj, request.user):
        raise Http404("Data object not found")

    content = json.dumps(obj.data or {}, indent=2, ensure_ascii=False)
    response = HttpResponse(content, content_type="application/json")
    response["Content-Disposition"] = (
        f'attachment; filename="{_build_data_object_filename(obj)}"'
    )
    return response



def _mechanical_csv_variables(obj, fields=None):
    """
    Select authorized curve columns from one record

    Parameters
    ----------
    obj : JSONData
        Record whose access has already been checked.
    fields : list of str, optional
        Requested paths in download order, or None for all available curves.

    Returns
    -------
    list of dict
        Complete curve columns used by the plot viewer.

    Raises
    ------
    ValueError
        No curves exist or requested paths are empty or unavailable.
    """
    data = metadata_view(obj.data)
    variables = _extract_plot_variables(data, units=data.get("units", {}))
    if not variables:
        raise ValueError(f"Data object {obj.pk} has no numeric stress or strain series to export.")
    if fields is not None:
        by_key = {variable["key"]: variable for variable in variables}
        if not fields or any(field not in by_key for field in fields):
            raise ValueError("Choose at least one available CSV column. Reload the detail page if the selection is outdated.")
        variables = [by_key[field] for field in dict.fromkeys(fields)]
    return variables


def _build_mechanical_csv_download(objects, fields=None, as_zip=False):
    """
    Prepare complete CSV downloads before sending any bytes

    Larger output spills to a temporary file. Each ZIP entry is written in
    turn, keeping the full batch of curve arrays out of memory.

    Parameters
    ----------
    objects : iterable of JSONData
        Accessible records in selection order.
    fields : list of str, optional
        Specific curve paths for a single record.
    as_zip : bool, optional
        Package multiple objects as separate CSV entries.

    Returns
    -------
    FileResponse
        CSV or ZIP attachment that owns and closes the temporary buffer.
    """
    buffer = SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
    try:
        if as_zip:
            with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
                for obj in objects:
                    variables = _mechanical_csv_variables(obj)
                    name = f"{_build_data_object_filename(obj)[:-5]}_{obj.pk}_curves.csv"
                    with archive.open(name, "w") as entry:
                        write_mechanical_csv(entry, variables)
            filename = "stress_strain_csv.zip"
            content_type = "application/zip"
        else:
            obj = next(iter(objects))
            write_mechanical_csv(buffer, _mechanical_csv_variables(obj, fields))
            filename = f"{_build_data_object_filename(obj)[:-5]}_{obj.pk}_curves.csv"
            content_type = "text/csv; charset=utf-8"
        buffer.seek(0)
        return FileResponse(buffer, as_attachment=True, filename=filename, content_type=content_type)
    except Exception:
        buffer.close()
        raise


@login_required
@require_GET
def mechanical_csv_export_view(request, pk):
    """
    Download all or selected curves from an accessible data object

    Parameters
    ----------
    request : HttpRequest
        Authenticated request with optional selected field paths.
    pk : int
        Requested data object identifier.

    Returns
    -------
    HttpResponse
        CSV attachment or detail page redirect with selection feedback.
    """
    obj = get_object_or_404(accessible_objects(request.user).select_related("owner"), pk=pk)
    if not _user_can_access_object(obj, request.user):
        raise Http404("Data object not found")
    try:
        scope = request.GET.get("scope", "all")
        if scope not in {"all", "selected"}:
            raise ValueError("Choose all CSV columns or select specific columns.")
        fields = request.GET.getlist("fields") if scope == "selected" else None
        return _build_mechanical_csv_download([obj], fields=fields)
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("json_data_detail", pk=pk)


def _export_selected_mechanical_csv(request, owned_only=False):
    """
    Check the full selection before building individual CSV files

    Parameters
    ----------
    request : HttpRequest
        Authenticated POST containing selected object identifiers.
    owned_only : bool, optional
        Restrict My Data downloads to records owned by the requester.

    Returns
    -------
    HttpResponse
        Complete attachment or redirect with actionable feedback.
    """
    back = "json_data_list" if owned_only else "search"
    raw_ids = request.POST.getlist("selected_objects")
    try:
        if not raw_ids or len(raw_ids) > 1000:
            raise ValueError("Select between 1 and 1,000 data objects to export as CSV.")
        try:
            ids = list(dict.fromkeys(int(value) for value in raw_ids))
        except (TypeError, ValueError):
            raise ValueError("Some selected objects are unavailable. Refresh the list and select them again.")
        if any(value < 1 or value > 2**63 - 1 for value in ids):
            raise ValueError("Some selected objects are unavailable. Refresh the list and select them again.")
        objects = JSONData.objects.filter(pk__in=ids)
        if owned_only:
            objects = objects.filter(owner=request.user)
        else:
            objects = objects.filter(
                Q(owner=request.user) | Q(access_type="all") | Q(shared_users=request.user)
            ).distinct()
        if set(objects.values_list("pk", flat=True)) != set(ids):
            raise ValueError("Some selected objects are unavailable. Refresh the list and select them again.")
        return _build_mechanical_csv_download(
            (objects.get(pk=pk) for pk in ids), as_zip=len(ids) > 1,
        )
    except (ValueError, JSONData.DoesNotExist) as error:
        message = str(error) if isinstance(error, ValueError) else "Some selected objects are unavailable. Refresh the list and select them again."
        messages.error(request, message)
        return redirect(back)


@login_required
@require_POST
def export_selected_my_data_csv_view(request):
    """
    Export selected owned objects as CSV files

    Parameters
    ----------
    request : HttpRequest
        Authenticated selection submitted from My Data.

    Returns
    -------
    HttpResponse
        CSV, ZIP, or selection feedback redirect.
    """
    return _export_selected_mechanical_csv(request, owned_only=True)


@login_required
@require_POST
def export_selected_search_csv_view(request):
    """
    Export selected accessible search results as CSV files

    Parameters
    ----------
    request : HttpRequest
        Authenticated selection submitted from search results.

    Returns
    -------
    HttpResponse
        CSV, ZIP, or selection feedback redirect.
    """
    return _export_selected_mechanical_csv(request)


def _is_number_value(value):
    """
    Return True when value is a numeric type but not bool
    """
    return isinstance(value, Number) and not isinstance(value, bool)


def _is_numeric_list(value):
    """
    Return True when value is a non-empty list containing only numeric values
    """
    return (
        isinstance(value, list)
        and len(value) > 0
        and all(_is_number_value(item) for item in value)
    )




def _format_detail_label(path):
    """
    Format a detail label without changing original field names
    """
    parts = []

    for raw_part in path.split("."):
        clean_part = raw_part.split("[")[0].strip()

        if clean_part:
            parts.append(clean_part)

    return " / ".join(parts)






def _detail_path_labels(path):
    """
    Label array items without interpreting punctuation in uploaded field names

    Parameters
    ----------
    path : tuple
        Original dictionary keys and array indices.

    Returns
    -------
    list of str
        Group labels that retain each field name and array item's identity.
    """
    return [f"Item {part + 1}" if isinstance(part, int) else part for part in path]


def _build_detail_rows(data, prefix=()):
    """
    Build detail rows in schema order and retain every supplied field

    Only dictionary fields are ordered; array items and stored values stay unchanged.

    Parameters
    ----------
    data : object
        JSON value to display.
    prefix : tuple, optional
        Original dictionary keys and array indices within the data object.

    Returns
    -------
    list of dict
        Display rows for scalar values, arrays, and nested metadata.

    Rules
    -----
    - Show str directly
    - Show single numbers directly
    - Show list[str] directly
    - Show short list[number] directly and longer list[number] collapsed
    - Show bool, empty values, and complex arrays without dropping them
    - Recurse into dict and list[dict]
    """
    rows = []
    label = " / ".join(_detail_path_labels(prefix))

    if isinstance(data, dict):
        if not data:
            if not prefix:
                return rows
            rows.append(
                {
                    "label": label,
                    "path": prefix,
                    "type": "json",
                    "summary": "Empty object",
                    "json_value": json.dumps(data, indent=2, ensure_ascii=False),
                }
            )
            return rows

        for key, value in ordered_metadata_items(data, prefix):
            full_key = prefix + (key,)
            rows.extend(_build_detail_rows(value, full_key))
        return rows

    if isinstance(data, list):
        if len(data) == 0:
            rows.append(
                {
                    "label": label,
                    "path": prefix,
                    "type": "json",
                    "summary": "Empty list",
                    "json_value": json.dumps(data, indent=2, ensure_ascii=False),
                }
            )
            return rows

        if all(isinstance(item, str) and item.strip() for item in data):
            rows.append(
                {
                    "label": label,
                    "path": prefix,
                    "type": "string_list",
                    "value": data,
                }
            )
            return rows

        if _is_numeric_list(data):
            rows.append(
                {
                    "label": label,
                    "path": prefix,
                    "type": "numeric_array",
                    "value": data,
                    "count": len(data),
                    "is_inline": len(data) <= SHORT_NUMERIC_ARRAY_INLINE_LIMIT,
                    "json_value": json.dumps(data, indent=2, ensure_ascii=False),
                }
            )
            return rows

        if not all(isinstance(item, dict) for item in data):
            rows.append(
                {
                    "label": label,
                    "path": prefix,
                    "type": "json",
                    "summary": f"Array with {len(data)} item(s)",
                    "json_value": json.dumps(data, indent=2, ensure_ascii=False),
                }
            )
            return rows

        for index, item in enumerate(data):
            item_prefix = prefix + (index,) if len(data) > 1 else prefix
            rows.extend(_build_detail_rows(item, item_prefix))
        return rows

    if isinstance(data, str):
        if not data.strip():
            rows.append(
                {
                    "label": label,
                    "path": prefix,
                    "type": "empty",
                    "value": "",
                }
            )
            return rows

        rows.append(
            {
                "label": label,
                "path": prefix,
                "type": "string",
                "value": data,
            }
        )
        return rows

    if isinstance(data, bool):
        rows.append(
            {
                "label": label,
                "path": prefix,
                "type": "boolean",
                "value": str(data).lower(),
            }
        )
        return rows

    if _is_number_value(data):
        rows.append(
            {
                "label": label,
                "path": prefix,
                "type": "number",
                "value": data,
            }
        )
        return rows

    if data is None:
        rows.append(
            {
                "label": label,
                "path": prefix,
                "type": "empty",
                "value": "",
            }
        )
        return rows

    rows.append(
        {
            "label": label,
            "path": prefix,
            "type": "json",
            "summary": type(data).__name__,
            "json_value": json.dumps(data, indent=2, ensure_ascii=False, default=str),
        }
    )
    return rows


def _find_group_child(children, label):
    """Return an existing group child with the matching label

    Parameters
    ----------
    children : list
        Candidate child rows in the temporary group tree.
    label : str
        Group label to find.

    Returns
    -------
    dict or None
        The matching group row, or None when no match exists.
    """
    for child in children:
        if child.get("type") == "_group" and child.get("label") == label:
            return child
    return None


def _insert_auto_grouped_child(children, parts, row):
    """Insert one detail row into a nested group tree

    Parameters
    ----------
    children : list
        Mutable list of child rows at the current tree level.
    parts : list
        Ordered path parts for the row label.
    row : dict
        Detail row to insert.
    """
    if not parts:
        return

    if len(parts) == 1:
        leaf_row = row.copy()
        leaf_row["label"] = parts[0]
        children.append(leaf_row)
        return

    group_label = parts[0]
    group_node = _find_group_child(children, group_label)

    if group_node is None:
        group_node = {
            "type": "_group",
            "label": group_label,
            "children": [],
        }
        children.append(group_node)

    _insert_auto_grouped_child(group_node["children"], parts[1:], row)


def _count_group_leaves(node):
    """Count displayable leaf rows under a temporary group node

    Parameters
    ----------
    node : dict
        Temporary group node or detail row.

    Returns
    -------
    int
        Number of leaf rows below the node.
    """
    if node.get("type") != "_group":
        return 1

    return sum(_count_group_leaves(child) for child in node.get("children", []))


def _flatten_group_node(node, prefix=None):
    """Flatten a temporary group that does not need a collapsible section

    Parameters
    ----------
    node : dict
        Temporary group node to flatten.
    prefix : list, optional
        Parent labels already collected for the flattened label.

    Returns
    -------
    list
        Detail rows with restored slash-separated labels.
    """
    prefix = list(prefix or []) + [node.get("label", "")]
    rows = []

    for child in node.get("children", []):
        if child.get("type") == "_group":
            rows.extend(_flatten_group_node(child, prefix))
            continue

        leaf_row = child.copy()
        leaf_row["label"] = " / ".join(prefix + [str(child.get("label", ""))])
        rows.append(leaf_row)

    return rows


def _finalize_group_node(node):
    """
    Convert each actual nested object into a collapsible group

    Single child objects keep their structural group instead of being flattened.

    Parameters
    ----------
    node : dict
        Temporary group node.

    Returns
    -------
    dict
        Collapsible group row used by the templates.
    """
    children = []

    for child in node.get("children", []):
        if child.get("type") != "_group":
            children.append(child)
            continue

        children.append(_finalize_group_node(child))

    return {
        "type": "group",
        "label": node.get("label", ""),
        "children": children,
        "count": _count_group_leaves(node),
    }


def _split_flat_group_label(label):
    """Split a flat metadata label into a group prefix and child label

    Parameters
    ----------
    label : str
        Flat field label to inspect.

    Returns
    -------
    tuple or None
        The prefix and child label when a supported split is found.
    """
    if not isinstance(label, str) or " / " in label:
        return None

    for separator in ("_", "-"):
        if separator in label:
            prefix, child = label.split(separator, 1)

            if prefix.strip() and child.strip():
                return prefix.strip(), child.strip()

    for index, character in enumerate(label[1:], start=1):
        if character.isupper():
            prefix = label[:index].strip()
            child = label[index:].strip()

            if prefix and child:
                return prefix, child

            break

    return None


def _group_repeated_flat_roots(rows):
    """Group top-level fields that share a repeated flat-name prefix

    Parameters
    ----------
    rows : list
        Detail rows after nested JSON path grouping.

    Returns
    -------
    list
        Rows with repeated flat prefixes converted into groups.
    """
    prefix_counts = {}

    for row in rows:
        label = str(row.get("label", ""))
        split_label = _split_flat_group_label(label)

        if split_label is None:
            continue

        prefix, _child = split_label

        if prefix:
            prefix_counts[prefix] = prefix_counts.get(prefix, 0) + 1

    for row in rows:
        label = str(row.get("label", ""))

        if " / " in label:
            continue

        if label in prefix_counts:
            prefix_counts[label] += 1

    repeated_prefixes = {
        prefix
        for prefix, count in prefix_counts.items()
        if count >= 2
    }

    if not repeated_prefixes:
        return rows

    grouped_rows = []
    root_groups = {}

    for row in rows:
        label = str(row.get("label", ""))
        split_label = _split_flat_group_label(label)
        matched_prefix = None

        if label in repeated_prefixes:
            matched_prefix = label
            child_label = "value"
        elif split_label is not None and split_label[0] in repeated_prefixes:
            matched_prefix, child_label = split_label
        else:
            child_label = label

        if matched_prefix is None:
            grouped_rows.append(row)
            continue

        if matched_prefix not in root_groups:
            root_groups[matched_prefix] = {
                "type": "_group",
                "label": matched_prefix,
                "children": [],
            }
            grouped_rows.append(root_groups[matched_prefix])

        child_row = row.copy()
        child_row["label"] = child_label
        root_groups[matched_prefix]["children"].append(child_row)

    return grouped_rows


def _group_detail_rows(detail_rows):
    """
    Group hierarchical detail rows into nested collapsible sections

    Original path parts preserve actual nesting, including objects with one child.
    Literal punctuation and common prefixes do not create groups.

    Parameters
    ----------
    detail_rows : list
        Flat detail rows built from the JSON object.

    Returns
    -------
    list
        Detail rows and collapsible groups ready for rendering.
    """
    tree_rows = []

    for row in detail_rows:
        parts = _detail_path_labels(row["path"])
        if len(parts) > 1:
            _insert_auto_grouped_child(tree_rows, parts, row)
            continue

        tree_rows.append(row)

    grouped_rows = []

    for row in tree_rows:
        if row.get("type") != "_group":
            grouped_rows.append(row)
            continue

        grouped_rows.append(_finalize_group_node(row))

    return grouped_rows



PLOT_FIELD_PREFIXES = ("stress_", "strain_", "plastic_strain_")
EQUIVALENT_PLOT_FIELDS = frozenset({
    "equivalent_stress", "equivalent_strain", "equivalent_plastic_strain",
})
MECHANICAL_TENSOR_COMPONENTS = ("11", "22", "33", "12", "13", "23")


def _get_plot_variable_unit(key, units):
    """
    Return the unit label for a plot variable

    Parameters
    ----------
    key : str
        Mechanical field name from the current schema.
    units : object
        Uploaded unit metadata.

    Returns
    -------
    str
        Unit label, or an empty string for dimensionless or unspecified units.
    """
    if not isinstance(units, dict):
        return ""

    if key.startswith("stress_") or key == "equivalent_stress":
        unit = units.get("Stress", "")
    elif key.startswith(("strain_", "plastic_strain_")) or key in {
        "equivalent_strain",
        "equivalent_plastic_strain",
    }:
        unit = units.get("Strain", "")
    else:
        unit = ""

    if unit in ("", None):
        return ""

    if unit == 1 or str(unit).strip() == "1":
        return ""

    return str(unit)


def _get_plot_variable_kind(key):
    """
    Return the mechanical variable kind for one plot key

    Parameters
    ----------
    key : str
        Mechanical field name from the current schema.

    Returns
    -------
    str
        Variable kind used to select and pair plot axes.
    """
    if key.startswith("stress_") or key == "equivalent_stress":
        return "stress"

    if key.startswith("plastic_strain_") or key == "equivalent_plastic_strain":
        return "plastic_strain"

    if key.startswith("strain_") or key == "equivalent_strain":
        return "strain"

    return ""


def _get_plot_component(key):
    """
    Return the tensor component suffix or equivalent marker
    """
    if key.startswith("stress_"):
        return key.replace("stress_", "", 1)

    if key.startswith("plastic_strain_"):
        return key.replace("plastic_strain_", "", 1)

    if key.startswith("strain_"):
        return key.replace("strain_", "", 1)

    if key.startswith("equivalent_"):
        return "equivalent"

    return ""


def _get_plot_symbol_label(key):
    """
    Return an ASCII notation key for one plot variable

    Parameters
    ----------
    key : str
        Mechanical field name from the current schema.

    Returns
    -------
    str
        Plot symbol corresponding to the field.
    """
    component = _get_plot_component(key)

    if key == "equivalent_stress":
        return "sigma_eq"

    if key == "equivalent_strain":
        return "epsilon_eq"

    if key == "equivalent_plastic_strain":
        return "epsilon_p_eq"

    if key.startswith("stress_"):
        return f"sigma_{component}"

    if key.startswith("plastic_strain_"):
        return f"epsilon_p_{component}"

    if key.startswith("strain_"):
        return f"epsilon_{component}"

    return key


def _get_plot_display_label(key):
    """
    Return display notation for one plot variable

    Parameters
    ----------
    key : str
        Mechanical field name from the current schema.

    Returns
    -------
    str
        Human readable symbol for the axis selector.
    """
    if key == "equivalent_stress":
        return "\u03c3_eq"

    if key == "equivalent_strain":
        return "\u03b5_eq"

    if key == "equivalent_plastic_strain":
        return "\u03b5_p,eq"

    component = _get_plot_component(key)

    if key.startswith("stress_"):
        return f"σ_{component}"

    if key.startswith("plastic_strain_"):
        return f"ε_p,{component}"

    if key.startswith("strain_"):
        return f"ε_{component}"

    return key


def _build_plot_variable(full_key, key, values, units):
    """
    Build one template-ready plot variable dictionary
    """
    return {
        "key": full_key,
        "label": _format_plot_variable_label(full_key),
        "short_label": key,
        "symbol_label": _get_plot_symbol_label(key),
        "display_label": _get_plot_display_label(key),
        "kind": _get_plot_variable_kind(key),
        "component": _get_plot_component(key),
        "unit": _get_plot_variable_unit(key, units),
        "values": values,
    }


def _get_component_arrays(group, prefix):
    """
    Return component arrays for a stress or strain tensor group
    """
    if not isinstance(group, dict):
        return None

    arrays = {}

    for component in MECHANICAL_TENSOR_COMPONENTS:
        key = f"{prefix}_{component}"
        value = group.get(key)

        if not _is_numeric_list(value):
            return None

        arrays[component] = value

    return arrays


def _calculate_equivalent_stress(arrays):
    """
    Calculate von Mises equivalent stress values
    """
    count = min(len(values) for values in arrays.values())
    values = []

    for index in range(count):
        s11 = arrays["11"][index]
        s22 = arrays["22"][index]
        s33 = arrays["33"][index]
        s12 = arrays["12"][index]
        s13 = arrays["13"][index]
        s23 = arrays["23"][index]
        equivalent = math.sqrt(
            0.5 * (
                ((s11 - s22) ** 2)
                + ((s22 - s33) ** 2)
                + ((s33 - s11) ** 2)
            )
            + (3 * ((s12 ** 2) + (s13 ** 2) + (s23 ** 2)))
        )
        values.append(equivalent)

    return values


def _calculate_equivalent_strain(arrays):
    """
    Calculate von Mises equivalent strain values
    """
    count = min(len(values) for values in arrays.values())
    values = []

    for index in range(count):
        e11 = arrays["11"][index]
        e22 = arrays["22"][index]
        e33 = arrays["33"][index]
        e12 = arrays["12"][index]
        e13 = arrays["13"][index]
        e23 = arrays["23"][index]
        mean_strain = (e11 + e22 + e33) / 3
        equivalent = math.sqrt(
            (2 / 3) * (
                ((e11 - mean_strain) ** 2)
                + ((e22 - mean_strain) ** 2)
                + ((e33 - mean_strain) ** 2)
                + (2 * ((e12 ** 2) + (e13 ** 2) + (e23 ** 2)))
            )
        )
        values.append(equivalent)

    return values


def _extract_equivalent_plot_variables(data, units):
    """
    Calculate equivalent curves only when the corresponding field is absent

    Supplied values remain authoritative, including explicitly empty arrays.
    Missing curves use the existing formulas and current schema field names.

    Parameters
    ----------
    data : object
        Stored data object containing mechanical result groups.
    units : object
        Uploaded unit metadata.

    Returns
    -------
    list of dict
        Calculated curves for missing equivalent fields.
    """
    if not isinstance(data, dict):
        return []

    variables = []
    groups = (
        ("stress", "stress", "equivalent_stress", _calculate_equivalent_stress),
        ("total_strain", "strain", "equivalent_strain", _calculate_equivalent_strain),
        ("plastic_strain", "plastic_strain", "equivalent_plastic_strain", _calculate_equivalent_strain),
    )
    for group_name, prefix, key, calculate in groups:
        group = data.get(group_name)
        if not isinstance(group, dict) or key in group:
            continue
        arrays = _get_component_arrays(group, prefix)
        if arrays is None:
            continue
        variable = _build_plot_variable(f"{group_name}.{key}", key, calculate(arrays), units)
        variable["calculated"] = True
        variable["field_parts"] = (group_name, key)
        variable["input_paths"] = [f"{group_name}.{prefix}_{component}" for component in arrays]
        variables.append(variable)

    return variables


def _extract_plot_variables(data, prefix="", units=None, field_parts=()):
    """
    Recursively extract plot-ready numeric arrays for mechanical variables

    Supplied equivalent curves follow the current schema names. Calculated
    curves supplement missing fields without replacing uploaded values.

    Parameters
    ----------
    data : object
        Metadata subtree being inspected.
    prefix : str, optional
        Original path of the subtree.
    units : object, optional
        Uploaded unit metadata for the plotted values.
    field_parts : tuple, optional
        Compatibility-view keys and list indices leading to the subtree.

    Returns
    -------
    list of dict
        Supplied and calculated mechanical curves for the detail page.
    """
    variables = []

    if isinstance(data, dict):
        for key, value in data.items():
            full_key = f"{prefix}.{key}" if prefix else key
            parts = (*field_parts, key)

            is_plot_field = key.startswith(PLOT_FIELD_PREFIXES) or key in EQUIVALENT_PLOT_FIELDS
            if is_plot_field and _is_numeric_list(value):
                variable = _build_plot_variable(full_key, key, value, units)
                variable["field_parts"] = parts
                variables.append(variable)
            elif isinstance(value, (dict, list)):
                variables.extend(_extract_plot_variables(value, full_key, units, parts))

    elif isinstance(data, list):
        for index, item in enumerate(data):
            if isinstance(item, (dict, list)):
                item_prefix = f"{prefix}[{index}]"
                variables.extend(_extract_plot_variables(item, item_prefix, units, (*field_parts, index)))

    if not prefix:
        variables.extend(_extract_equivalent_plot_variables(data, units))

    return variables


def _graph_plot_variables(metadata):
    """Read mechanical result series without scanning snapshot grain and voxel fields"""
    results = {group: metadata[group] for group in MECHANICAL_RESULT_GROUPS if group in metadata}
    return _extract_plot_variables(results, units=metadata.get("units", {}))


def _format_plot_variable_label(path):
    """
    Format a plot variable label with the parent group and field name
    """
    parts = [part for part in _format_detail_label(path).split(" / ") if part]

    if len(parts) >= 2 and parts[-2] in {"total_strain", "plastic_strain", "stress"}:
        group_label = parts[-2].replace("_", " ").capitalize()
        return f"{group_label}: {parts[-1]}"

    return parts[-1] if parts else path




MECHANICAL_BC_DIRECTIONS = ("X", "Y", "Z")


def _format_compact_value(value):
    """
    Return a compact display value for one scalar or list

    Load numbers use two decimal places with half-up rounding. Stored values
    remain unchanged, and short numeric lists use the same display precision.

    Parameters
    ----------
    value : object
        Uploaded value to display in a load detail.

    Returns
    -------
    str
        Compact text with two decimal places for numbers.
    """
    if isinstance(value, list):
        if len(value) <= 6:
            return "[" + ", ".join(_format_compact_value(item) for item in value) + "]"

        return f"[{len(value)} values]"

    if _is_number_value(value):
        with localcontext() as context:
            context.rounding = ROUND_HALF_UP
            text = format(Decimal(str(value)), ".2f")
        return "0.00" if text == "-0.00" else text

    if value in (None, ""):
        return ""

    return str(value)


def _normalize_applied_load(load):
    """
    Return display-ready details for one applied load entry

    Order tensor components and round their displayed numbers to two decimals.
    Raw values and integer step numbers remain intact.

    Parameters
    ----------
    load : object
        One supplied applied load record.

    Returns
    -------
    dict or None
        Load values and readable details, or None for an empty entry.
    """
    if not isinstance(load, dict):
        return None

    details = []

    for key in ("magnitude", "frequency", "duration", "R", "step"):
        if key not in load:
            continue

        value = load.get(key)
        display = _format_compact_value(value)
        if key == "step" and _is_number_value(value):
            display = str(value)
        if key == "magnitude" and isinstance(value, dict):
            parts = []
            for component, amount in ordered_metadata_items(value, ("mechanical_BC", "applied_load", "magnitude")):
                formatted = _format_compact_value(amount) if _is_number_value(amount) else json.dumps(amount, ensure_ascii=False)
                parts.append(f"{json.dumps(component, ensure_ascii=False)}: {formatted}")
            display = "{" + ", ".join(parts) + "}"

        details.append(
            {
                "key": key,
                "value": value,
                "display": display,
            }
        )

    if not details:
        return None

    return {
        "magnitude": load.get("magnitude"),
        "frequency": load.get("frequency"),
        "duration": load.get("duration"),
        "R": load.get("R"),
        "step": load.get("step"),
        "details": details,
        "summary": ", ".join(
            f"{detail['key']}: {detail['display']}"
            for detail in details
            if detail["display"] != ""
        ),
    }


def _get_mechanical_target_type(vertices):
    """
    Return the display target type from normalized vertices
    """
    normalized_vertices = {
        str(vertex).strip().upper()
        for vertex in vertices
        if str(vertex).strip()
    }

    if normalized_vertices == set(MECHANICAL_BC_VERTICES):
        return "Whole cube"

    if len(normalized_vertices) == 4:
        return "Face"

    if len(normalized_vertices) == 2:
        return "Edge"

    return "Point"


def _get_mechanical_target_label(vertices):
    """
    Return a compact target label for a mechanical boundary condition
    """
    target_type = _get_mechanical_target_type(vertices)

    if target_type == "Whole cube":
        return "Whole cube"

    if len(vertices) == 1:
        return vertices[0]

    return " - ".join(vertices)


def _get_load_for_axis(applied_loads, load_index, is_group_target):
    """
    Return the load entry for one loaded axis
    """
    if load_index < len(applied_loads):
        return applied_loads[load_index]

    if is_group_target and len(applied_loads) == 1:
        return applied_loads[0]

    return {}


def _get_mechanical_quantity(loading_type, units):
    """
    Label a boundary quantity with its explicitly supplied unit

    Direction arrows can represent different quantities. These labels keep
    that distinction visible without deriving units from the load values.

    Parameters
    ----------
    loading_type : object
        Supplied mechanical loading type.
    units : object
        Unit metadata from the shared compatibility view.

    Returns
    -------
    tuple of str
        Readable quantity label and its unit, or two empty strings when absent.
    """
    if not isinstance(loading_type, str) or not loading_type.strip():
        return "", ""

    unit_key = {"force": "Force", "displacement": "Length", "stress": "Stress", "strain": "Strain"}.get(loading_type)
    if not unit_key:
        return loading_type.capitalize(), ""
    raw_unit = units.get(unit_key) if isinstance(units, dict) and unit_key else None
    unit = raw_unit.strip() if isinstance(raw_unit, str) else ""
    if loading_type == "strain" and (unit == "1" or type(raw_unit) in (int, float) and raw_unit == 1):
        unit = "-"
    label = loading_type.capitalize()
    return (f"{label} ({unit})" if unit else f"{label} · unit not supplied"), unit


def _build_mechanical_bc_items(data):
    """
    Build normalized mechanical boundary condition items for the cube viewer

    Full cube stress and strain tensors remain separate from scalar axis loads.

    Parameters
    ----------
    data : dict
        Stored simulation data containing mechanical boundary conditions.

    Returns
    -------
    list of dict
        Targets with scalar axes or complete tensor load entries.
    """
    mechanical_bc = data.get("mechanical_BC", [])

    if not isinstance(mechanical_bc, list):
        return []

    items = []

    for condition in mechanical_bc:
        if not isinstance(condition, dict):
            continue

        vertices = condition.get("vertex_list", [])
        constraints = condition.get("constraints", [])
        applied_loads = condition.get("applied_load", [])
        quantity_label, unit = _get_mechanical_quantity(condition.get("loading_type"), data.get("units"))

        if not isinstance(vertices, list):
            vertices = [vertices]

        vertices = [
            str(vertex).strip()
            for vertex in vertices
            if str(vertex).strip()
        ]

        if not vertices:
            continue

        if not isinstance(constraints, list):
            constraints = []

        if not isinstance(applied_loads, list):
            applied_loads = [applied_loads] if isinstance(applied_loads, dict) else []

        if (
            condition.get("loading_type") in ("stress", "strain")
            and len(vertices) == 8
            and len(set(vertices)) == 8
            and constraints == ["loaded"]
        ):
            tensor_loads = []
            for load in applied_loads:
                normalized_load = _normalize_applied_load(load)
                if normalized_load is not None:
                    magnitude = normalized_load.get("magnitude")
                    components = []
                    if isinstance(magnitude, dict):
                        for key in ("xx", "xy", "xz", "yx", "yy", "yz", "zx", "zy", "zz"):
                            if key in magnitude:
                                components.append({
                                    "key": key,
                                    "value": magnitude[key],
                                    "display": _format_compact_value(magnitude[key]),
                                })
                    normalized_load["tensor_components"] = components
                    tensor_loads.append(normalized_load)
            items.append({
                "vertex": "Whole cube",
                "vertices": vertices,
                "target_type": "Whole cube",
                "axes": [],
                "is_tensor_load": True,
                "tensor_loads": tensor_loads,
                "loading_type": condition.get("loading_type", ""),
                "loading_mode": condition.get("loading_mode", ""),
                "quantity_label": quantity_label,
                "unit": unit,
            })
            continue

        load_index = 0
        axes = []
        is_group_target = len(vertices) > 1

        for index, direction in enumerate(MECHANICAL_BC_DIRECTIONS):
            status = ""
            if index < len(constraints):
                status = str(constraints[index]).strip().casefold()

            normalized_load = None

            if status == "loaded":
                load = _get_load_for_axis(applied_loads, load_index, is_group_target)
                normalized_load = _normalize_applied_load(load)
                load_index += 1

            axes.append(
                {
                    "direction": direction,
                    "status": status,
                    "load": normalized_load,
                    "load_details": normalized_load["details"] if normalized_load else [],
                    "load_summary": normalized_load["summary"] if normalized_load else "",
                    "magnitude": normalized_load["magnitude"] if normalized_load else None,
                }
            )

        items.append(
            {
                "vertex": _get_mechanical_target_label(vertices),
                "vertices": vertices,
                "target_type": _get_mechanical_target_type(vertices),
                "axes": axes,
                "loading_type": condition.get("loading_type", ""),
                "loading_mode": condition.get("loading_mode", ""),
                "quantity_label": quantity_label,
                "unit": unit,
            }
        )

    defined_vertices = {
        vertex
        for item in items
        for vertex in item.get("vertices", [])
    }
    free_axes = [
        {
            "direction": direction,
            "status": "free",
            "load": "",
            "load_details": [],
            "load_summary": "",
            "magnitude": None,
        }
        for direction in MECHANICAL_BC_DIRECTIONS
    ]

    has_tensor_load = any(item.get("is_tensor_load") for item in items)
    for vertex in MECHANICAL_BC_VERTICES:
        if has_tensor_load or vertex in defined_vertices:
            continue

        items.append(
            {
                "vertex": vertex,
                "vertices": [vertex],
                "target_type": "Point",
                "axes": free_axes,
                "loading_type": "",
                "loading_mode": "",
                "is_defined": False,
            }
        )

    for item in items:
        item.setdefault("is_defined", True)

    return items


def _get_mechanical_target_layout(item):
    """
    Prepare connections only for actual cube edges and external faces

    Vertex names and their supplied order remain unchanged. Unknown names or
    other vertex combinations keep the existing text display.

    Parameters
    ----------
    item : dict
        Normalized boundary condition for the cube viewer.

    Returns
    -------
    dict
        Connection kind and face grid positions, or no connection layout.
    """
    vertices = item["vertices"]
    target_type = item["target_type"]
    expected_count = {"Edge": 2, "Face": 4}.get(target_type)
    if len(vertices) != expected_count:
        return {}

    normalized = [vertex.upper() for vertex in vertices]
    if len(set(normalized)) != expected_count:
        return {}
    if not all(vertex in MECHANICAL_BC_VERTICES for vertex in normalized):
        return {}

    varying_axes = []
    for axis in range(1, 4):
        if len({vertex[axis] for vertex in normalized}) == 2:
            varying_axes.append(axis)

    if target_type == "Edge" and len(varying_axes) == 1:
        return {"kind": "edge"}
    if target_type != "Face" or len(varying_axes) != 2:
        return {}

    corners = []
    for name, vertex in zip(vertices, normalized):
        corners.append({
            "name": name,
            "column": 1 + 2 * int(vertex[varying_axes[0]]),
            "row": 1 + 2 * int(vertex[varying_axes[1]]),
        })
    return {"kind": "face", "vertices": corners}


def _group_mechanical_bc_items(items):
    """
    Group ordinary XYZ conditions by target without duplicating tensor records

    Tensor records use their own panel. Each ordinary row keeps its original
    item and source index without changing the cube viewer data.

    Parameters
    ----------
    items : list of dict
        Boundary conditions prepared for the cube viewer.

    Returns
    -------
    list of dict
        Nonempty target groups with their rows in the original relative order.
    """
    groups = []
    for target_type, label in (
        ("Point", "Points"),
        ("Edge", "Edges"),
        ("Face", "Faces"),
        ("Whole cube", "Whole cube"),
    ):
        rows = []
        for source_index, item in enumerate(items):
            if item["target_type"] == target_type and not item.get("is_tensor_load"):
                rows.append({
                    "item": item,
                    "source_index": source_index,
                    "target_layout": _get_mechanical_target_layout(item),
                })
        if rows:
            groups.append({"target_type": target_type, "label": label, "rows": rows})
    return groups






@login_required
@require_POST
@transaction.atomic
def json_data_sharing_view(request, pk):
    """
    Update sharing settings for one data object

    Serialize share changes with operations that check access under the object lock.

    Parameters
    ----------
    request : HttpRequest
        Incoming POST request.
    pk : int
        Data object primary key.

    Returns
    -------
    HttpResponse
        Redirect to the detail page.
    """
    obj = get_object_or_404(JSONData.objects.select_for_update(), pk=pk, owner=request.user)
    action = request.POST.get("action", "").strip()

    if action == "add_user":
        if obj.access_type == "all":
            messages.error(
                request,
                "Public data objects cannot be shared with specific users. Use Search to find public data.",
            )
            return redirect("json_data_detail", pk=obj.pk)

        username = request.POST.get("share_user", "")
        share_user = _find_share_user(username)

        if share_user is None:
            messages.error(request, "No user was found with that username.")
            return redirect("json_data_detail", pk=obj.pk)

        if share_user == request.user:
            messages.error(request, "You already own this data object.")
            return redirect("json_data_detail", pk=obj.pk)

        was_already_shared = obj.shared_users.filter(pk=share_user.pk).exists()
        obj.shared_users.add(share_user)

        if not was_already_shared:
            _create_shared_data_notification(obj, request.user, share_user)

        messages.success(request, f"Shared with {share_user.username}.")
        return redirect("json_data_detail", pk=obj.pk)

    if action == "remove_user":
        user_id = request.POST.get("user_id")
        share_user = get_object_or_404(User, pk=user_id)
        obj.shared_users.remove(share_user)
        messages.success(request, f"Removed sharing for {share_user.username}.")
        return redirect("json_data_detail", pk=obj.pk)

    messages.error(request, "Choose a valid sharing action.")
    return redirect("json_data_detail", pk=obj.pk)


@login_required
@require_POST
@transaction.atomic
def json_data_delete_view(request, pk):
    """
    Delete one JSON data object owned by the current user

    Lock the object before collecting references so a concurrent graph write
    cannot add a connection after cascade discovery.

    Parameters
    ----------
    request : HttpRequest
        Explicit owner deletion request.
    pk : int
        Owned data object identifier.

    Returns
    -------
    HttpResponse
        Redirect to My Data after the complete deletion.
    """
    obj = get_object_or_404(JSONData.objects.select_for_update().only("pk"), pk=pk, owner=request.user)
    obj.delete()
    messages.success(request, "Data object deleted successfully.")
    return redirect("json_data_list")






@login_required
def json_data_detail_view(request, pk):
    """
    Display a user-friendly detail page for one accessible JSON data object

    Supplied fields follow schema properties order at each level. The plots and
    boundary condition summaries display the four omitted result fields.

    Parameters
    ----------
    request : HttpRequest
        Authenticated request for the detail page.
    pk : int
        Primary key of the data object.

    Returns
    -------
    HttpResponse
        Detail page for an accessible record.
    """
    obj = get_object_or_404(
        accessible_objects(request.user).select_related("owner").prefetch_related("shared_users"),
        pk=pk,
    )

    if not _user_can_access_object(obj, request.user):
        raise Http404("Data object not found")

    try:
        scope = read_scope(request.GET)
    except ValueError as exc:
        return render(request, "pages/graph.html", {"selection_error": str(exc)}, status=400)
    if not includes_record(obj, request.user, scope):
        raise Http404("Data object not found")
    detail_tab = "graph" if request.GET.getlist("tab") == ["graph"] else "details"
    detail_rows = _build_detail_rows(obj.data or {}) if detail_tab == "details" else []
    visualized_fields = {field_name(name) for name in VISUALIZED_DETAIL_FIELDS}
    detail_rows = [
        row for row in detail_rows
        if field_name(row["path"][0]) not in visualized_fields
    ]
    for index, row in enumerate(detail_rows):
        row["value_id"] = f"detail-value-{index}"

    display_rows = _group_detail_rows(detail_rows)
    metadata = metadata_view(obj.data)
    if detail_tab == "graph":
        plot_variables = _graph_plot_variables(metadata)
    else:
        plot_variables = _extract_plot_variables(metadata, units=metadata.get("units", {}))
    mechanical_bc_items = _build_mechanical_bc_items(metadata)
    is_owner = obj.owner_id == request.user.id

    if is_owner:
        detail_back_url_name = "json_data_list"
        detail_back_label = "Back to My Data"
        detail_breadcrumb_label = "My Data"
    elif _user_has_specific_share(obj, request.user):
        detail_back_url_name = "share"
        detail_back_label = "Back to Share"
        detail_breadcrumb_label = "Share"
    else:
        detail_back_url_name = "search"
        detail_back_label = "Back to Search"
        detail_breadcrumb_label = "Search"

    context = {
        "data_object": obj,
        "detail_tab": detail_tab,
        "metadata": metadata,
        "detail_title": _assistant_text(metadata.get("title")),
        "detail_rows": display_rows,
        "plot_variables": plot_variables,
        "mechanical_bc_items": mechanical_bc_items,
        "mechanical_bc_tensors": [item for item in mechanical_bc_items if item.get("is_tensor_load")],
        "mechanical_bc_groups": _group_mechanical_bc_items(mechanical_bc_items),
        "shared_users": obj.shared_users.order_by("username"),
        "detail_back_url_name": detail_back_url_name,
        "detail_back_label": detail_back_label,
        "detail_breadcrumb_label": detail_breadcrumb_label,
    }
    context.update(navigation_context(request))
    view = "detailed" if request.GET.getlist("view") == ["detailed"] else "compact"
    context.update(object_graph_links(obj.pk, view, context["graph_context"], request.GET.get("scope", ""), detail=True))
    if context["detail_tab"] == "graph":
        from .detail_relationships import build_relationship_graph
        from .graph_related import add_discovery_links

        graph = build_relationship_graph(metadata, plot_variables, view=view, original=obj.data)
        add_discovery_links(graph, obj, context, request.user)
        graph["has_loading_details"] = any(item["is_defined"] for item in mechanical_bc_items)
        context["relationship_graph"] = graph
    return render(request, "pages/data_detail.html", context)
