"""Authorization policy for recovery creation."""

from rbac.services.permission_resolver import PermissionResolver


class RecoveryPolicy:
    @staticmethod
    def can_create(actor):
        if not getattr(actor, "is_authenticated", False):
            return False
        return bool(
            actor.is_superuser
            or PermissionResolver.has(actor, "recovery.create")
        )
