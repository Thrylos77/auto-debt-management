"""Authorization and scope rules for Customer operations."""

from core.security import is_system_actor
from rbac.services.permission_resolver import PermissionResolver


class CustomerPolicy:
    """Centralize customer action authorization and portfolio scope."""

    @staticmethod
    def has_write_scope(actor, customer):
        """Return whether the actor may mutate this customer's lifecycle."""
        if is_system_actor(actor):
            return True
        if not getattr(actor, "is_authenticated", False):
            return False
        if actor.is_superuser or PermissionResolver.has(actor, "customer.lifecycle_all"):
            return True
        return bool(
            customer.portfolio_id is not None
            and customer.portfolio.commercial_id == actor.pk
        )

    @staticmethod
    def can_update(actor, customer):
        """Authorize customer data updates without inheriting global read grants."""
        if is_system_actor(actor, "customer.update"):
            return True
        if not getattr(actor, "is_authenticated", False):
            return False
        if not (actor.is_superuser or PermissionResolver.has(actor, "customer.update")):
            return False
        return bool(
            actor.is_superuser
            or (
                customer.portfolio_id is not None
                and customer.portfolio.commercial_id == actor.pk
            )
        )

    @staticmethod
    def has_read_scope(actor, customer):
        """Return whether the actor may read this customer's information."""
        if is_system_actor(actor):
            return True
        if not getattr(actor, "is_authenticated", False):
            return False
        if actor.is_superuser or PermissionResolver.has(actor, "customer.list_all"):
            return True
        return bool(
            customer.portfolio_id is not None
            and customer.portfolio.commercial_id == actor.pk
        )

    @staticmethod
    def has_scope(actor, customer):
        """Backward-compatible alias for write scope; never grants from read-all."""
        return CustomerPolicy.has_write_scope(actor, customer)

    @staticmethod
    def can_transition(actor, customer, permission_code):
        """Authorize a lifecycle transition independently from global read access."""
        if is_system_actor(actor, permission_code):
            return True
        if not getattr(actor, "is_authenticated", False):
            return False
        if not (actor.is_superuser or PermissionResolver.has(actor, permission_code)):
            return False
        return CustomerPolicy.has_write_scope(actor, customer)

    @staticmethod
    def can_view_timeline(actor, customer):
        """Authorize timeline reads using the read scope, not lifecycle write scope."""
        if is_system_actor(actor, "customer.timeline"):
            return True
        if not getattr(actor, "is_authenticated", False):
            return False
        if not (actor.is_superuser or PermissionResolver.has(actor, "customer.timeline")):
            return False
        return CustomerPolicy.has_read_scope(actor, customer)
