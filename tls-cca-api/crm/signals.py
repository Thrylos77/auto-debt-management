"""Signals handling internal portfolio redistribution on user deactivation."""

from django.dispatch import receiver

from core.events import user_deactivated
from core.security import create_system_actor

from .services.portfolio_services import transfer_active_portfolios_of_commercial


@receiver(user_deactivated)
def transfer_portfolios_on_user_deactivated(
    sender,
    user,
    successor_user=None,
    reason=None,
    actor=None,
    **kwargs,
):
    """Transfer portfolios as an explicitly authorized deactivation side effect."""
    if successor_user is None:
        return

    transfer_reason = reason or f"Leaving commercial '{user}' deactivated"
    transfer_active_portfolios_of_commercial(
        from_commercial=user,
        to_commercial=successor_user,
        transferred_by=create_system_actor(
            source="crm.signals.transfer_portfolios_on_user_deactivated",
            reason=transfer_reason,
            permissions={"portfolio.transfer"},
        ),
        reason=transfer_reason,
    )
