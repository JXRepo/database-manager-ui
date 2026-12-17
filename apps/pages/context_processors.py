from django.db import DatabaseError

from .models import DataNotification, UploadCapacityState
from .object_storage import with_object_labels
from .upload_capacity import UNAVAILABLE, capacity_enabled, check_capacity


def storage_notices(request):
    """Keep operator thresholds private and show the upload decision to its owner"""
    user = getattr(request, "user", None)
    if not capacity_enabled() or not user or not user.is_authenticated:
        return {}
    page = getattr(getattr(request, "resolver_match", None), "view_name", None)
    notices = {}
    if page == "upload_json" or (user.is_superuser and page == "admin:index"):
        reading = check_capacity()
        notices["upload_pause"] = UNAVAILABLE if reading is None else reading.pause_for(user)
        if user.is_superuser:
            notices["storage_level"] = reading.level if reading else None
            notices["storage_budgets"] = reading.budgets if reading else ()
            notices["storage_unavailable"] = reading is None
    elif user.is_superuser:
        try:
            notices["storage_level"] = UploadCapacityState.objects.values_list("level", flat=True).first()
        except DatabaseError:
            notices["storage_unavailable"] = True
    return notices


def shared_data_notifications(request):
    """
    Return shared data notification data for the top navigation
    """
    user = getattr(request, "user", None)

    if user is None or not user.is_authenticated:
        return {
            "shared_data_count": 0,
            "shared_data_notifications": [],
        }

    notification_queryset = (
        DataNotification.for_recipient(user)
        .select_related("actor", "data_object", "data_object__owner")
        .order_by("is_read", "-created_at")
    )

    notifications = []

    for notification in with_object_labels(notification_queryset, prefix="data_object__")[:5]:
        notifications.append(
            {
                "notification_id": notification.id,
                "data_object_id": notification.data_object_id,
                "id": notification.data_object_id,
                "title": notification.display_title,
                "owner": notification.actor.username,
                "message": notification.message,
                "is_read": notification.is_read,
                "created_at": notification.created_at,
                "uploaded_at": notification.created_at,
            }
        )

    return {
        "shared_data_count": notification_queryset.filter(is_read=False).count(),
        "shared_data_notifications": notifications,
    }
