"""Financial integrity tests for legacy recovery processing."""

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import ValidationError

from crm.models import Portfolio
from receivables.models import Debt, DebtStatus, Recovery, Term, TermStatus
from receivables.services.recovery_services import create_recovery
from sales.models import CreditSale


@pytest.fixture
def financial_chain(db, new_user, new_customer):
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        total_amount=Decimal("100.00"),
        deposit=Decimal("0.00"),
        month_duration=2,
    )
    debt = Debt.objects.create(
        sale=sale,
        init_amount=Decimal("100.00"),
        balance=Decimal("100.00"),
        month_duration=2,
        regulation_mode="TEST",
        debt_status=DebtStatus.ONGOING,
    )
    first_term = Term.objects.create(
        debt=debt,
        term_date=date.today(),
        except_amount=Decimal("100.00"),
    )
    return new_user, sale, debt, first_term


@pytest.mark.django_db
def test_recovery_cannot_exceed_term_remaining_and_rolls_back(financial_chain):
    actor, _, debt, term = financial_chain

    first = create_recovery(
        commercial=actor,
        term=term,
        amount=Decimal("65.00"),
        payment_mode="cash",
    )
    assert first.amount == Decimal("65.00")

    with pytest.raises(ValidationError):
        create_recovery(
            commercial=actor,
            term=term,
            amount=Decimal("36.00"),
            payment_mode="cash",
        )

    debt.refresh_from_db()
    term.refresh_from_db()
    assert debt.balance == Decimal("35.00")
    assert term.pay_amount == Decimal("65.00")
    assert Recovery.objects.filter(term=term).count() == 1


@pytest.mark.django_db
def test_recovery_cannot_overdraw_debt_across_different_terms(financial_chain):
    actor, _, debt, first_term = financial_chain
    second_term = Term.objects.create(
        debt=debt,
        term_date=date.today(),
        except_amount=Decimal("100.00"),
    )

    create_recovery(
        commercial=actor,
        term=first_term,
        amount=Decimal("70.00"),
        payment_mode="cash",
    )
    with pytest.raises(ValidationError):
        create_recovery(
            commercial=actor,
            term=second_term,
            amount=Decimal("31.00"),
            payment_mode="cash",
        )

    debt.refresh_from_db()
    second_term.refresh_from_db()
    assert debt.balance == Decimal("30.00")
    assert second_term.pay_amount == Decimal("0.00")


@pytest.mark.django_db
def test_recovery_idempotency_key_returns_existing_result(financial_chain):
    actor, _, debt, term = financial_chain
    first = create_recovery(
        commercial=actor,
        term=term,
        amount=Decimal("40.00"),
        payment_mode="cash",
        idempotency_key=" cash-register-2026-0001 ",
    )
    replay = create_recovery(
        commercial=actor,
        term=term,
        amount=Decimal("40.00"),
        payment_mode="cash",
        idempotency_key="cash-register-2026-0001",
    )

    debt.refresh_from_db()
    term.refresh_from_db()
    assert replay.pk == first.pk
    assert debt.balance == Decimal("60.00")
    assert term.pay_amount == Decimal("40.00")
    assert Recovery.objects.filter(term=term).count() == 1

    with pytest.raises(ValidationError):
        create_recovery(
            commercial=actor,
            term=term,
            amount=Decimal("41.00"),
            payment_mode="cash",
            idempotency_key="cash-register-2026-0001",
        )


@pytest.mark.django_db
def test_paid_debt_and_term_cannot_receive_additional_recovery(financial_chain):
    actor, _, debt, term = financial_chain
    recovery = create_recovery(
        commercial=actor,
        term=term,
        amount=Decimal("100.00"),
        payment_mode="cash",
    )
    debt.refresh_from_db()
    term.refresh_from_db()
    assert debt.balance == Decimal("0.00")
    assert debt.debt_status == DebtStatus.PAID
    assert term.pay_amount == Decimal("100.00")
    assert term.term_status == TermStatus.PAID

    with pytest.raises(ValidationError):
        create_recovery(
            commercial=actor,
            term=term,
            amount=Decimal("1.00"),
            payment_mode="cash",
        )
    assert recovery.pk is not None


@pytest.mark.django_db
def test_recovery_records_are_immutable(financial_chain):
    actor, _, _, term = financial_chain
    recovery = Recovery.objects.create(
        commercial=actor,
        term=term,
        amount=Decimal("10.00"),
    )
    recovery.amount = Decimal("9.00")
    with pytest.raises(RuntimeError, match="immutable"):
        recovery.save()
    with pytest.raises(RuntimeError, match="cannot be deleted"):
        recovery.delete()
    with pytest.raises(RuntimeError, match="Financial records"):
        Recovery.objects.filter(pk=recovery.pk).update(amount=Decimal("9.00"))


@pytest.mark.django_db
def test_financial_history_relations_are_protected(financial_chain):
    _, sale, debt, term = financial_chain
    with pytest.raises(ProtectedError):
        sale.delete()
    with pytest.raises(RuntimeError, match="cannot be deleted"):
        debt.delete()
    with pytest.raises(RuntimeError, match="cannot be deleted"):
        term.delete()


@pytest.mark.django_db
def test_term_and_debt_queryset_bulk_mutations_are_blocked(financial_chain):
    _, _, debt, term = financial_chain
    with pytest.raises(RuntimeError, match="Financial records"):
        Debt.objects.filter(pk=debt.pk).update(balance=Decimal("5.00"))
    with pytest.raises(RuntimeError, match="Financial records"):
        Term.objects.filter(pk=term.pk).update(pay_amount=Decimal("5.00"))


@pytest.mark.django_db
def test_debt_origin_and_installment_schedule_are_immutable(financial_chain):
    _, _, debt, term = financial_chain

    debt.init_amount = Decimal("110.00")
    with pytest.raises(DjangoValidationError, match="initial financial terms are immutable"):
        debt.save()

    term.refresh_from_db()
    term.except_amount = Decimal("90.00")
    with pytest.raises(DjangoValidationError, match="due date and expected amount are immutable"):
        term.save()


@pytest.mark.django_db
def test_financial_queryset_bulk_writes_are_rejected(financial_chain):
    _, sale, debt, term = financial_chain
    from sales.models import CreditSale

    with pytest.raises(RuntimeError, match="domain services"):
        CreditSale.objects.filter(pk=sale.pk).update(total_amount=Decimal("200.00"))
    with pytest.raises(RuntimeError, match="Financial records"):
        Debt.objects.filter(pk=debt.pk).bulk_update([debt], ["balance"])
    with pytest.raises(RuntimeError, match="Financial records"):
        Term.objects.filter(pk=term.pk).bulk_update([term], ["pay_amount"])


@pytest.mark.django_db
def test_recovery_rejects_inconsistent_portfolio_aggregate_without_partial_writes(
    new_user, new_customer
):
    portfolio = Portfolio.objects.create(
        ref="PF_RECOVERY_UNDERFLOW",
        commercial=new_user,
        balance=Decimal("0.00"),
    )
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        portfolio=portfolio,
        total_amount=Decimal("100.00"),
    )
    debt = Debt.objects.create(
        sale=sale,
        init_amount=Decimal("100.00"),
        balance=Decimal("100.00"),
        month_duration=1,
        regulation_mode="TEST",
        debt_status=DebtStatus.ONGOING,
    )
    term = Term.objects.create(
        debt=debt,
        term_date=date.today(),
        except_amount=Decimal("100.00"),
    )

    with pytest.raises(ValidationError, match="portfolio outstanding balance"):
        create_recovery(
            commercial=new_user,
            term=term,
            amount=Decimal("25.00"),
            payment_mode="cash",
        )

    debt.refresh_from_db()
    term.refresh_from_db()
    portfolio.refresh_from_db()
    assert debt.balance == Decimal("100.00")
    assert term.pay_amount == Decimal("0.00")
    assert portfolio.balance == Decimal("0.00")
    assert Recovery.objects.filter(term=term).count() == 0
