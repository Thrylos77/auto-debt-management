"""Shared guardrails for sensitive, service-controlled admin records."""

from django.contrib import admin


class SensitiveReadOnlyAdminMixin:
    """Expose sensitive records to superusers without permitting direct writes.

    Business and security changes must use their domain service or API so that
    authorization, validation, history, audit and related events are preserved.
    """

    actions = None

    def has_module_permission(self, request):
        user = getattr(request, "user", None)
        return bool(
            getattr(user, "is_authenticated", False)
            and user.is_active
            and user.is_staff
            and user.is_superuser
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)


class SensitiveReadOnlyAdmin(SensitiveReadOnlyAdminMixin, admin.ModelAdmin):
    """ModelAdmin wrapper for sensitive service-controlled records."""


class SensitiveReadOnlyInline:
    """Read-only inline companion for a sensitive parent admin."""

    extra = 0
    can_delete = False

    def has_view_permission(self, request, obj=None):
        user = getattr(request, "user", None)
        return bool(
            getattr(user, "is_authenticated", False)
            and user.is_active
            and user.is_staff
            and user.is_superuser
        )

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)
