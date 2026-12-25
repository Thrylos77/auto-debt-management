"""Atomicity and approved-sale immutability tests."""

from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from django.core.exceptions import ValidationError

from crm.models import Portfolio
from receivables.models import Debt, Term
from receivables.services.recovery_services import create_recovery
from sales.models import CreditSale, CreditSaleStatus
from sales.services import creditsale_services


@pytest.mark.django_db
def test_approval_creates_debt_schedule_and_status_atomically(new_user, new_customer):
    portfolio = Portfolio.objects.create(
        ref="PF_ATOMIC_APPROVAL",
        commercial=new_user,
    )
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        portfolio=portfolio,
        total_amount=Decimal("100.00"),
        deposit=Decimal("10.00"),
        month_duration=3,
    )

    approved = creditsale_services.update_credit_sale_status(
        sale,
        CreditSaleStatus.APPROVED,
        user=new_user,
    )

    approved.refresh_from_db()
    debt = Debt.objects.get(sale=approved)
    terms = list(Term.objects.filter(debt=debt).order_by("term_date"))
    assert approved.status == CreditSaleStatus.APPROVED
    assert debt.init_amount == Decimal("90.00")
    assert debt.balance == Decimal("90.00")
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("90.00")
    assert portfolio.history.filter(balance=Decimal("90.00")).exists()
    assert len(terms) == 3
    assert sum((term.except_amount for term in terms), Decimal("0.00")) == Decimal("90.00")

    creditsale_services.update_credit_sale_status(
        approved,
        CreditSaleStatus.APPROVED,
        user=new_user,
    )
    assert Debt.objects.filter(sale=approved).count() == 1
    assert Term.objects.filter(debt=debt).count() == 3
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("90.00")


@pytest.mark.django_db
def test_approval_rolls_back_status_debt_and_terms_when_event_fails(
    new_user,
    new_customer,
    monkeypatch,
):
    portfolio = Portfolio.objects.create(
        ref="PF_ATOMIC_ROLLBACK",
        commercial=new_user,
    )
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        portfolio=portfolio,
        total_amount=Decimal("100.00"),
        deposit=Decimal("0.00"),
        month_duration=2,
    )

    def fail_event(**kwargs):
        raise RuntimeError("event delivery failed")

    monkeypatch.setattr(creditsale_services.credit_sale_status_changed, "send", fail_event)
    with pytest.raises(RuntimeError, match="event delivery failed"):
        creditsale_services.update_credit_sale_status(
            sale,
            CreditSaleStatus.APPROVED,
            user=new_user,
        )

    sale.refresh_from_db()
    assert sale.status == CreditSaleStatus.PENDING_APPROVAL
    assert not Debt.objects.filter(sale=sale).exists()
    assert not Term.objects.filter(debt__sale=sale).exists()
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("0.00")


@pytest.mark.django_db
def test_sale_financial_fields_are_locked_after_debt_creation(new_user, new_customer):
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        total_amount=Decimal("100.00"),
        deposit=Decimal("10.00"),
    )
    creditsale_services.update_credit_sale_status(
        sale,
        CreditSaleStatus.APPROVED,
        user=new_user,
    )

    sale.refresh_from_db()
    sale.total_amount = Decimal("120.00")
    with pytest.raises(ValidationError, match="cannot be modified"):
        sale.save()


@pytest.mark.django_db
def test_api_returns_validation_response_for_sale_financial_mutation_after_approval(
    new_user, new_customer
):
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        total_amount=Decimal("100.00"),
        deposit=Decimal("10.00"),
    )
    creditsale_services.update_credit_sale_status(
        sale, CreditSaleStatus.APPROVED, user=new_user
    )

    client = APIClient()
    client.force_authenticate(user=new_user)
    response = client.patch(
        reverse("creditsale-detail", kwargs={"pk": sale.pk}),
        {"total_amount": "120.00"},
        format="json",
    )

    assert response.status_code == 400
    sale.refresh_from_db()
    assert sale.total_amount == Decimal("100.00")


@pytest.mark.django_db
def test_api_rejects_deposit_above_sale_total(new_user, new_customer):
    client = APIClient()
    client.force_authenticate(user=new_user)
    response = client.post(
        reverse("creditsale-list"),
        {
            "customer": new_customer.pk,
            "total_amount": "100.00",
            "deposit": "100.01",
        },
        format="json",
    )
    assert response.status_code == 400
    assert not CreditSale.objects.filter(
        customer=new_customer, total_amount=Decimal("100.00")
    ).exists()


@pytest.mark.django_db
def test_portfolio_balance_tracks_approved_debt_and_recoveries(new_user, new_customer):
    portfolio = Portfolio.objects.create(
        ref="PF_RECOVERY_AGGREGATE",
        commercial=new_user,
    )
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        portfolio=portfolio,
        total_amount=Decimal("120.00"),
        deposit=Decimal("20.00"),
        month_duration=1,
    )
    creditsale_services.update_credit_sale_status(
        sale,
        CreditSaleStatus.APPROVED,
        user=new_user,
    )

    debt = Debt.objects.get(sale=sale)
    term = Term.objects.get(debt=debt)
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("100.00")

    create_recovery(
        commercial=new_user,
        term=term,
        amount=Decimal("35.00"),
        payment_mode="cash",
    )
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("65.00")
    assert portfolio.history.filter(balance=Decimal("65.00")).exists()

    create_recovery(
        commercial=new_user,
        term=term,
        amount=Decimal("65.00"),
        payment_mode="bank_transfer",
    )
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("0.00")
