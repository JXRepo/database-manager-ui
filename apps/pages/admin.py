"""Keep research records and access credentials out of generic editing forms"""

from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group, User

from .models import AccountProfile, JSONData, ResearchCollection, UploadJob
from .password_reset import confirmation_fields


admin.site.unregister([User, Group])


class OperatorOnly:
    """Reserve credential and permission management for trusted operators"""

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(Group)
class PermissionGroupAdmin(OperatorOnly, GroupAdmin):
    """Restrict groups as well as direct user permissions"""


@admin.register(User)
class AccountAdmin(OperatorOnly, UserAdmin):
    """Allow account maintenance without bypassing object ownership or lifecycle rules"""

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def has_delete_permission(self, request, obj=None):
        if not super().has_delete_permission(request, obj):
            return False
        return obj is None or not any(
            model.objects.filter(owner=obj).exists() for model in (JSONData, ResearchCollection, UploadJob)
        )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and "email" in form.changed_data:
            AccountProfile.objects.filter(user=obj).update(**confirmation_fields())
        if change and {"is_active", "is_staff", "is_superuser"}.intersection(form.changed_data):
            profile, _ = AccountProfile.objects.select_for_update().get_or_create(user=obj)
            profile.session_revision += 1
            profile.save(update_fields=["session_revision"])
