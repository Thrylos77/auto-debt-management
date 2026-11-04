"""Audit events are immutable records and are visible only to superusers."""

from django.contrib import admin

from core.admin import SensitiveReadOnlyAdmin
from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(SensitiveReadOnlyAdmin):
    list_display = ("occurred_at", "category", "action", "status", "actor_user", "resource_type", "resource_id")
    list_filter = ("category", "status", "action")
    search_fields = ("correlation_id", "resource_id", "actor_user__username", "actor_user__email")
