"""Queryset scoping for receivables and related financial records."""

from django.db.models import Q

from rbac.services.permission_resolver import PermissionResolver
from sales.models import CreditSale
from receivables.models import Debt, Recovery, Term


def get_sales_scope(actor, *, global_permission: str | None = None):
    """Return sales in the actor's scope, optionally expanding explicit access."""
    if not getattr(actor, "is_authenticated", False):
        return CreditSale.objects.none()
    if actor.is_superuser:
        return CreditSale.objects.all()
    if global_permission and PermissionResolver.has(actor, global_permission):
        return CreditSale.objects.all()
    return CreditSale.objects.filter(
        Q(commercial=actor) | Q(portfolio__commercial=actor)
    ).distinct()


def get_debts_for_user(actor, *, include_global_read=False):
    return Debt.objects.filter(
        sale__in=get_sales_scope(
            actor, global_permission="debt.list_all" if include_global_read else None
        )
    ).select_related("sale", "sale__customer", "sale__commercial", "sale__portfolio")


def get_terms_for_user(actor, *, include_global_read=False):
    return Term.objects.filter(
        debt__sale__in=get_sales_scope(
            actor, global_permission="term.list_all" if include_global_read else None
        )
    ).select_related("debt", "debt__sale", "debt__sale__customer")


def get_recoveries_for_user(actor, *, include_global_read=False):
    return Recovery.objects.filter(
        term__debt__sale__in=get_sales_scope(
            actor,
            global_permission="recovery.list_all" if include_global_read else None,
        )
    ).select_related(
        "commercial",
        "term",
        "term__debt",
        "term__debt__sale",
        "term__debt__sale__customer",
    )


def can_access_term(actor, term) -> bool:
    """Prevent a recovery creator from posting against another portfolio's term."""
    if term is None:
        return False
    if not getattr(actor, "is_authenticated", False):
        return False
    return get_sales_scope(
        actor,
        global_permission="recovery.create_all",
    ).filter(pk=term.debt.sale_id).exists()
