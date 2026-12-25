"""Transactional services for legacy credit-sale status transitions."""

from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from crm.models import Portfolio
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.events import credit_sale_status_changed
from rbac.services.permission_resolver import PermissionResolver
from receivables.models import Debt, DebtStatus
from receivables.services import term_services
from sales.models import CreditSale, CreditSaleStatus
from sales.policies.credit_sale_policy import CreditSalePolicy


@transaction.atomic
def update_credit_sale_status(sale, new_status, user=None):
    """Lock a sale and commit its status/debt/schedule as one operation.

    ``CreditSale`` is the legacy V07 bridge and will be replaced by ``Sale`` in
    V08.  Until then, approval and debt creation must never commit separately.
    """
    if getattr(sale, "pk", None) is None:
        raise ValidationError(_("A persisted sale is required."))
    if new_status not in dict(CreditSaleStatus.choices):
        raise ValidationError({"status": _("Unsupported credit-sale status.")})

    actor = user if user is not None else None
    locked_sale = CreditSale.objects.select_for_update().get(pk=sale.pk)
    if not CreditSalePolicy.can_change_status(actor, locked_sale, new_status):
        raise PermissionDenied(_("You do not have permission to change this sale status."))

    previous_status = locked_sale.status
    if new_status == CreditSaleStatus.APPROVED and previous_status != CreditSaleStatus.APPROVED:
        if locked_sale.deposit > locked_sale.total_amount:
            raise ValidationError({"deposit": _("Deposit cannot exceed the total sale amount.")})

        debt_amount = (locked_sale.total_amount - locked_sale.deposit).quantize(Decimal("0.01"))
        if debt_amount < 0:
            raise ValidationError({"deposit": _("Deposit cannot exceed the total sale amount.")})

        # The sale row lock serializes all approval attempts.  The one-to-one
        # relation remains the final database guard against duplicate debts.
        debt = Debt.objects.filter(sale=locked_sale).first()
        if debt is None:
            debt = Debt.objects.create(
                sale=locked_sale,
                init_amount=debt_amount,
                balance=debt_amount,
                debt_status=DebtStatus.NOT_STARTED,
                regulation_mode="UNDEFINED",  # Legacy value; V09 introduces FinancingPlan.
                month_duration=locked_sale.month_duration,
            )
            try:
                monthly_payment = term_services.generate_terms_for_debt(debt, debt_amount)
            except DjangoValidationError as exc:
                detail = getattr(exc, "message_dict", None) or exc.messages
                raise ValidationError(detail) from exc
            if monthly_payment != debt.monthly_payment:
                debt.monthly_payment = monthly_payment
                debt.save(update_fields=["monthly_payment"])

            # Portfolio.balance is the aggregate outstanding debt for its
            # approved credit sales. Lock and save the row so simple-history
            # records the aggregate change inside this approval transaction.
            if locked_sale.portfolio_id and debt_amount > 0:
                portfolio = Portfolio.objects.select_for_update().get(
                    pk=locked_sale.portfolio_id
                )
                portfolio.balance += debt_amount
                portfolio.save(update_fields=["balance"])

    locked_sale.status = new_status
    locked_sale.save(update_fields=["status"])

    if previous_status != new_status:
        credit_sale_status_changed.send(
            sender=CreditSale,
            sale=locked_sale,
            actor=actor,
            previous_status=previous_status,
            new_status=new_status,
        )
    return locked_sale


def get_sales_for_user(user, *, include_global_read=False):
    """Return sales in the actor's mutation scope or explicit global read scope.

    The global ``creditsale.list_all`` grant is read-only. Mutation endpoints
    must keep the default commercial/portfolio scope.
    """
    if not getattr(user, "is_authenticated", False):
        return CreditSale.objects.none()
    if user.is_superuser:
        return CreditSale.objects.all()
    if include_global_read and PermissionResolver.has(user, "creditsale.list_all"):
        return CreditSale.objects.all()

    return CreditSale.objects.filter(
        Q(commercial=user) | Q(portfolio__commercial=user)
    ).distinct()
