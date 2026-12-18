from django.db import DatabaseError
from django.db.models import Count, F, Subquery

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

    visible = DataNotification.for_recipient(user)
    unread = visible.filter(is_read=False).order_by().values("recipient_id").annotate(n=Count("pk")).values("n")
    # Keep the badge and its five rows on the same permission snapshot.
    recent = visible.annotate(
        unread_count=Subquery(unread), actor_name=F("actor__username"),
    ).order_by("is_read", "-created_at", "-pk")

    notifications = []
    unread_count = 0
    for notification in with_object_labels(recent, prefix="data_object__")[:5]:
        unread_count = notification.unread_count or 0
        notifications.append(
            {
                "notification_id": notification.id,
                "data_object_id": notification.data_object_id,
                "id": notification.data_object_id,
                "title": notification.display_title,
                "owner": notification.actor_name,
                "message": notification.message,
                "is_read": notification.is_read,
                "created_at": notification.created_at,
                "uploaded_at": notification.created_at,
            }
        )

    return {
        "shared_data_count": unread_count,
        "shared_data_notifications": notifications,
    }
