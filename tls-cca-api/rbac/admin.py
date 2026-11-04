"""RBAC records are managed by domain services and declarative registries."""

from django.contrib import admin

from core.admin import SensitiveReadOnlyAdmin
from .models import Group, GroupMembership, Permission, Role, RoleAssignment


@admin.register(Permission)
class PermissionAdmin(SensitiveReadOnlyAdmin):
    list_display = ("code", "label", "namespace", "is_system")
    list_filter = ("is_system", "namespace")
    search_fields = ("code", "label", "namespace")


@admin.register(Role)
class RoleAdmin(SensitiveReadOnlyAdmin):
    list_display = ("name", "is_system", "is_assignable", "is_default", "managed_by_config")
    list_filter = ("is_system", "is_assignable", "is_default", "managed_by_config")
    search_fields = ("name", "description")


@admin.register(Group)
class GroupAdmin(SensitiveReadOnlyAdmin):
    list_display = ("name", "is_system")
    list_filter = ("is_system",)
    search_fields = ("name", "description")


@admin.register(RoleAssignment)
class RoleAssignmentAdmin(SensitiveReadOnlyAdmin):
    list_display = ("user", "role", "created_at", "created_by_id")
    search_fields = ("user__username", "user__email", "role__name")


@admin.register(GroupMembership)
class GroupMembershipAdmin(SensitiveReadOnlyAdmin):
    list_display = ("user", "group", "created_at", "created_by_id")
    search_fields = ("user__username", "user__email", "group__name")
