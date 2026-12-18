from django.urls import path
from django.urls import reverse_lazy
from django.contrib.auth import views as auth_views
from . import views
from .auth_views import HomeLogoutView, RateLimitedLoginView, RateLimitedPasswordChangeView, confirm_orcid_link
from .session_policy import session_status, sign_out_others
from .recovery_email import verify_recovery_email
from .credential_validation import validate_account_credentials
from .getting_started import getting_started_view
from .graph import graph_view, graph_vocabulary
from .graph_related import graph_related
from .knowledge_graph import object_knowledge_graph
from . import research_collections
from . import collection_relationships
from . import study_comparison_views
from . import study_curves
from . import study_analyses
from . import study_navigation
from .views import account_settings_view
from .registration import register_view
from .views import upload_json_view
from .upload_jobs import upload_jobs_view, upload_job_view
from .views import (
    json_data_list_view,
    json_data_detail_view,
    json_data_delete_view,
    json_data_export_view,
    json_data_sharing_view,
    notification_list_view,
    notification_mark_all_read_view,
    notification_open_view,
    share_view,
    shared_with_me_view,
    sharing_history_view,
    export_selected_search_results_view,
    export_selected_my_data_objects_view,
    delete_selected_my_data_objects_view,
    fair_assistant_ask_view,
    search_live_data_objects_view,
    search_view,
)

urlpatterns = [
    path("", views.index, name="index"),
    path("examples/private-example.json", views.download_example_json, name="download_example_json"),
    path("data-and-privacy/", views.data_privacy_view, name="data_privacy"),
    path("healthz/", views.healthz_view, name="healthz"),
    path("getting-started/", getting_started_view, name="getting_started"),
    path("accounts/logout/", HomeLogoutView.as_view(next_page=reverse_lazy("index")), name="logout"),
    path(
        "accounts/validate-credentials/",
        validate_account_credentials,
        name="validate_account_credentials",
    ),
    path(
        "login/",
        RateLimitedLoginView.as_view(),
        name="login",
    ),
    path("login/orcid/", views.orcid_login_view, name="orcid_login"),
    path(
        "logout/",
        HomeLogoutView.as_view(next_page=reverse_lazy("index")),
        name="home_logout",
    ),
    path("register/", register_view, name="register"),
    path("accounts/login/", RateLimitedLoginView.as_view(), name="login"),
    path("accounts/register/", register_view, name="register"),
    path("settings/", account_settings_view, name="account_settings"),
    path("settings/sign-out-others/", sign_out_others, name="sign_out_others"),
    path("session/status/", session_status, name="session_status"),
    path("settings/recovery-email/", verify_recovery_email, name="verify_recovery_email"),
    path("settings/orcid/connect/", views.orcid_connect_view, name="orcid_connect"),
    path("settings/orcid/confirm/", confirm_orcid_link, name="confirm_orcid_link"),
    path("settings/orcid/disconnect/", views.orcid_disconnect_view, name="orcid_disconnect"),
    path("settings/orcid/setup/", views.orcid_setup_credentials_view, name="orcid_setup_credentials"),
    path("settings/orcid/callback/", views.orcid_callback_view, name="orcid_callback"),
    path("password/change/", RateLimitedPasswordChangeView.as_view(), name="password_change"),
    path("accounts/password-change/", RateLimitedPasswordChangeView.as_view(), name="password_change"),
    path(
        "password/change/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="accounts/password_change_done.html",
        ),
        name="password_change_done",
    ),
    path(
        "accounts/password-change-done/",
        auth_views.PasswordChangeDoneView.as_view(template_name="accounts/password_change_done.html"),
        name="password_change_done",
    ),
    path("upload/", upload_json_view, name="upload_json"),
    path("upload/jobs/", upload_jobs_view, name="upload_jobs"),
    path("upload/jobs/<uuid:job_id>/", upload_job_view, name="upload_job"),
    path("assistant/ask/", fair_assistant_ask_view, name="fair_assistant_ask"),
    path("search/", search_view, name="search"),
    path("graph/", graph_view, name="graph"),
    path("graph/vocabulary/", graph_vocabulary, name="graph_vocabulary"),
    path("graph/objects/<int:pk>/related/", graph_related, name="graph_related"),
    path("graph/objects/<int:pk>/graph.jsonld", object_knowledge_graph, name="object_knowledge_graph"),
    path("graph/collections/", research_collections.collection_index, name="collection_index"),
    path("graph/selection/", research_collections.selection_create, name="graph_selection_create"),
    path("graph/selection/<str:token>/", research_collections.selection_detail, name="selection_detail"),
    path("graph/selection/<str:token>/save/", research_collections.collection_save, name="collection_save"),
    path("graph/selection/<str:token>/add/", research_collections.collection_add, name="collection_add"),
    path("graph/selection/<str:token>/export/", research_collections.selection_export, name="selection_export"),
    path("graph/selection/<str:token>/comparison.csv", study_comparison_views.selection_comparison_export, name="selection_comparison_export"),
    path("graph/selection/<str:token>/curves.json", study_curves.selection_study_curves, name="selection_study_curves"),
    path("graph/selection/<str:token>/study-state.json", study_navigation.selection_study_navigation, name="selection_study_navigation"),
    path("graph/collections/<int:pk>/", research_collections.collection_detail, name="collection_detail"),
    path("graph/collections/<int:pk>/edit/", research_collections.collection_update, name="collection_update"),
    path("graph/collections/<int:pk>/remove/", research_collections.collection_remove, name="collection_remove"),
    path("graph/collections/<int:pk>/clear-unavailable/", research_collections.collection_cleanup, name="collection_cleanup"),
    path("graph/collections/<int:pk>/delete/", research_collections.collection_delete, name="collection_delete"),
    path("graph/collections/<int:pk>/export/", research_collections.collection_export, name="collection_export"),
    path("graph/collections/<int:pk>/comparison.csv", study_comparison_views.collection_comparison_export, name="collection_comparison_export"),
    path("graph/collections/<int:pk>/curves.json", study_curves.collection_study_curves, name="collection_study_curves"),
    path("graph/collections/<int:pk>/study-state.json", study_navigation.collection_study_navigation, name="collection_study_navigation"),
    path("graph/collections/<int:pk>/analyses/save/", study_analyses.collection_analysis_save, name="collection_analysis_save"),
    path("graph/collections/<int:pk>/analyses/<int:analysis_pk>/open/", study_analyses.collection_analysis_open, name="collection_analysis_open"),
    path("graph/collections/<int:pk>/analyses/<int:analysis_pk>/delete/", study_analyses.collection_analysis_delete, name="collection_analysis_delete"),
    path("graph/collections/<int:pk>/relationships/save/", collection_relationships.collection_relationship_save, name="collection_relationship_save"),
    path("graph/collections/<int:pk>/relationships/<int:relationship_pk>/delete/", collection_relationships.collection_relationship_delete, name="collection_relationship_delete"),
    path("graph/collections/<int:pk>/relationships/export/", collection_relationships.collection_relationship_export, name="collection_relationship_export"),
    path("search/live-data/", search_live_data_objects_view, name="search_live_data_objects"),
    path("search/export-selected/", export_selected_search_results_view, name="export_selected_search_results"),
    path("search/export-csv/", views.export_selected_search_csv_view, name="export_selected_search_csv"),
    path("data-list/", json_data_list_view, name="json_data_list"),
    path("data-list/export-selected/", export_selected_my_data_objects_view, name="export_selected_my_data_objects"),
    path("data-list/export-csv/", views.export_selected_my_data_csv_view, name="export_selected_my_data_csv"),
    path("data-list/delete-selected/", delete_selected_my_data_objects_view, name="delete_selected_my_data_objects"),
    path("share/", share_view, name="share"),
    path("shared-with-me/", shared_with_me_view, name="shared_with_me"),
    path("sharing-history/", sharing_history_view, name="sharing_history"),
    path("notifications/", notification_list_view, name="notification_list"),
    path("notifications/mark-all-read/", notification_mark_all_read_view, name="notification_mark_all_read"),
    path("notifications/<int:pk>/open/", notification_open_view, name="notification_open"),
    path("data-list/<int:pk>/", json_data_detail_view, name="json_data_detail"),
    path("data-list/<int:pk>/export/", json_data_export_view, name="json_data_export"),
    path("data-list/<int:pk>/curves.csv", views.mechanical_csv_export_view, name="mechanical_csv_export"),
    path("data-list/<int:pk>/sharing/", json_data_sharing_view, name="json_data_sharing"),
    path("data-list/<int:pk>/delete/", json_data_delete_view, name="json_data_delete"),
]
