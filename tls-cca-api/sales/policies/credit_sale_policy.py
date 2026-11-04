"""Authorization and segregation-of-duties policies for credit sales."""

from core.security import is_system_actor
from rbac.services.permission_resolver import PermissionResolver
from sales.models import CreditSaleStatus


class CreditSalePolicy:
    """Enforce status-transition authorization at the service boundary."""

    @staticmethod
    def can_change_status(actor, sale, new_status):
        if is_system_actor(actor, "creditsale.change_status"):
            return True
        if not getattr(actor, "is_authenticated", False):
            return False
        if actor.is_superuser:
            return True
        if not PermissionResolver.has(actor, "creditsale.change_status"):
            return False
        is_in_actor_scope = bool(
            sale.commercial_id == actor.pk
            or (sale.portfolio_id is not None and sale.portfolio.commercial_id == actor.pk)
        )
        if not is_in_actor_scope and not PermissionResolver.has(
            actor, "creditsale.change_status_all"
        ):
            return False
        if new_status in (CreditSaleStatus.APPROVED, CreditSaleStatus.REJECTED):
            return sale.commercial_id != actor.id
        return True
