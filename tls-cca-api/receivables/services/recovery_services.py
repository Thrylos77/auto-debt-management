"""Atomic recovery creation with debt-first locking and retry-safe requests."""

from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.events import recovery_created
from crm.models import Portfolio
from receivables.models import (
    Debt,
    DebtStatus,
    Recovery,
    RecoveryPaymentMode,
    Term,
    TermStatus,
)
from receivables.policies.recovery_policy import RecoveryPolicy
from receivables.services.access_scope import can_access_term

_CENT = Decimal("0.01")


def _normalize_amount(value) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({"amount": "A valid monetary amount is required."}) from exc

    if not amount.is_finite() or amount <= 0:
        raise ValidationError({"amount": "Recovery amount must be positive."})
    if amount > Decimal("9999999999.99"):
        raise ValidationError({"amount": "Recovery amount exceeds the supported monetary precision."})
    if amount != amount.quantize(_CENT):
        raise ValidationError({"amount": "Recovery amount cannot have more than two decimal places."})
    return amount


def _matches_idempotent_recovery(recovery, *, term_id, amount, payment_mode):
    return (
        recovery.term_id == term_id
        and recovery.amount == amount
        and recovery.payment_mode == payment_mode
    )


def create_recovery(
    commercial,
    term,
    amount,
    payment_mode,
    receipt=None,
    idempotency_key=None,
):
    """Create one recovery and update its term/debt atomically.

    Lock order is always Debt → Term → Portfolio.  An optional actor-scoped
    idempotency key makes client retries return the original recovery instead
    of applying the same payment twice.  V09 will migrate this legacy contract
    to PaymentTransaction; this is intentionally not a generic V11 mechanism.
    """
    if not RecoveryPolicy.can_create(commercial):
        from rest_framework.exceptions import PermissionDenied

        raise PermissionDenied("You do not have permission to create a recovery.")

    if term is None or getattr(term, "pk", None) is None:
        raise ValidationError({"term": "A persisted payment term is required."})

    amount = _normalize_amount(amount)
    if payment_mode not in RecoveryPaymentMode.values:
        raise ValidationError({"payment_mode": "Unsupported recovery payment mode."})
    if idempotency_key is not None and not isinstance(idempotency_key, str):
        raise ValidationError({"idempotency_key": "Idempotency key must be text."})
    idempotency_key = (idempotency_key or "").strip() or None
    if idempotency_key and len(idempotency_key) > 100:
        raise ValidationError({"idempotency_key": "Idempotency key cannot exceed 100 characters."})

    with transaction.atomic():
        # Read the FK first, then lock parent before child. Every recovery path
        # follows this order so two payments on different terms of one debt
        # cannot overdraw that debt or deadlock each other.
        debt_id = Term.objects.filter(pk=term.pk).values_list("debt_id", flat=True).first()
        if debt_id is None:
            raise ValidationError({"term": "The selected payment term does not exist."})

        debt = (
            Debt.objects.select_for_update().get(pk=debt_id)
        )
        locked_term = Term.objects.select_for_update().get(pk=term.pk)
        if locked_term.debt_id != debt.pk:
            raise ValidationError({"term": "The payment term changed during the operation."})

        if not can_access_term(commercial, locked_term):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "You cannot record a recovery against a term outside your portfolio scope."
            )

        if idempotency_key:
            existing = Recovery.objects.filter(
                commercial=commercial,
                idempotency_key=idempotency_key,
            ).first()
            if existing:
                if _matches_idempotent_recovery(
                    existing,
                    term_id=locked_term.pk,
                    amount=amount,
                    payment_mode=payment_mode,
                ):
                    return existing
                raise ValidationError(
                    {"idempotency_key": "This key was already used for a different recovery request."}
                )

        term_remaining = locked_term.except_amount - locked_term.pay_amount
        if term_remaining <= 0:
            raise ValidationError({"term": "This payment term has no remaining balance."})
        if amount > term_remaining:
            raise ValidationError(
                {"amount": "Recovery amount cannot exceed the remaining amount of the term."}
            )
        if debt.balance <= 0 or amount > debt.balance:
            raise ValidationError(
                {"amount": "Recovery amount cannot exceed the remaining debt balance."}
            )
        if debt.debt_status == DebtStatus.PAID:
            raise ValidationError({"debt": "A paid debt cannot receive another recovery."})

        # A nested savepoint lets a concurrent request using the same key
        # recover gracefully from the database's unique constraint.
        try:
            with transaction.atomic():
                recovery = Recovery.objects.create(
                    commercial=commercial,
                    term=locked_term,
                    amount=amount,
                    payment_mode=payment_mode,
                    receipt=receipt,
                    idempotency_key=idempotency_key,
                )
        except IntegrityError:
            if not idempotency_key:
                raise
            existing = Recovery.objects.filter(
                commercial=commercial,
                idempotency_key=idempotency_key,
            ).first()
            if existing and _matches_idempotent_recovery(
                existing,
                term_id=locked_term.pk,
                amount=amount,
                payment_mode=payment_mode,
            ):
                return existing
            if existing:
                raise ValidationError(
                    {"idempotency_key": "This key was already used for a different recovery request."}
                )
            raise

        now = timezone.now()
        locked_term.pay_amount += amount
        term_fields = ["pay_amount"]
        if locked_term.pay_amount >= locked_term.except_amount:
            locked_term.term_status = TermStatus.PAID
            locked_term.payment_date = now
            term_fields.extend(["term_status", "payment_date"])
        else:
            new_status = TermStatus.PARTIALLY_PAID
            if locked_term.term_date and locked_term.term_date < now.date():
                new_status = TermStatus.PARTIALLY_OVERDUE
            if locked_term.term_status != new_status:
                locked_term.term_status = new_status
                term_fields.append("term_status")
        locked_term.save(update_fields=term_fields)

        debt.balance -= amount
        debt_fields = ["balance"]
        if debt.balance == 0:
            debt.debt_status = DebtStatus.PAID
            debt.close_date = now.date()
            debt_fields.extend(["debt_status", "close_date"])
        debt.save(update_fields=debt_fields)

        if debt.sale and debt.sale.portfolio_id:
            portfolio = Portfolio.objects.select_for_update().get(
                pk=debt.sale.portfolio_id
            )
            if portfolio.balance < amount:
                raise ValidationError(
                    {
                        "portfolio": (
                            "The portfolio outstanding balance is inconsistent "
                            "with the debt being recovered. Reconcile the portfolio "
                            "balance before recording this recovery."
                        )
                    }
                )
            portfolio.balance -= amount
            portfolio.save(update_fields=["balance"])

        recovery_created.send(
            sender=Recovery,
            recovery=recovery,
            actor=commercial,
            term=locked_term,
            debt=debt,
        )
        return recovery
