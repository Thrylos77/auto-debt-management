"""Regression tests for portfolio-scoped receivables access."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework.exceptions import PermissionDenied

from crm.models import Customer, Portfolio
from rbac.models import Permission, Role, RoleAssignment
from receivables.models import Debt, Recovery, Term, TermStatus
from receivables.services.recovery_services import create_recovery
from receivables.services.access_scope import (
    get_debts_for_user,
    get_recoveries_for_user,
    get_terms_for_user,
)
from sales.models import CreditSale

User = get_user_model()


def _grant(user, code):
    role, _ = Role.objects.get_or_create(name=f"SCOPE_{user.pk}_{code.replace('.', '_')}")
    permission, _ = Permission.objects.get_or_create(code=code, label=code)
    role.permissions.add(permission)
    RoleAssignment.objects.get_or_create(user=user, role=role)


def _financial_chain(commercial, suffix):
    """Build one internally consistent debt/term/recovery test scenario."""
    portfolio = Portfolio.objects.create(
        ref=f"PF_SCOPE_{suffix}",
        commercial=commercial,
        balance=Decimal("875.00"),
    )
    customer = Customer.objects.create(phone=f"+2410600{suffix:04d}", portfolio=portfolio)
    sale = CreditSale.objects.create(
        customer=customer,
        commercial=commercial,
        portfolio=portfolio,
        total_amount=Decimal("1000.00"),
        deposit=Decimal("100.00"),
        month_duration=1,
    )
    debt = Debt.objects.create(
        sale=sale,
        init_amount=Decimal("900.00"),
        balance=Decimal("875.00"),
        regulation_mode="TEST",
        month_duration=1,
    )
    term = Term.objects.create(
        debt=debt,
        term_date=date.today(),
        except_amount=Decimal("900.00"),
        pay_amount=Decimal("25.00"),
        term_status=TermStatus.PARTIALLY_PAID,
    )
    recovery = Recovery.objects.create(
        term=term,
        commercial=commercial,
        amount=Decimal("25.00"),
    )
    return debt, term, recovery


@pytest.mark.django_db
def test_receivables_querysets_are_limited_to_the_commercial_scope():
    first = User.objects.create_user(
        username="scope_first", email="scope_first@example.com", password="x"
    )
    second = User.objects.create_user(
        username="scope_second", email="scope_second@example.com", password="x"
    )
    first_debt, first_term, first_recovery = _financial_chain(first, 11)
    second_debt, second_term, second_recovery = _financial_chain(second, 12)

    assert list(get_debts_for_user(first).values_list("pk", flat=True)) == [first_debt.pk]
    assert list(get_terms_for_user(first).values_list("pk", flat=True)) == [first_term.pk]
    assert list(get_recoveries_for_user(first).values_list("pk", flat=True)) == [first_recovery.pk]

    assert second_debt.pk not in get_debts_for_user(first).values_list("pk", flat=True)
    assert second_term.pk not in get_terms_for_user(first).values_list("pk", flat=True)
    assert second_recovery.pk not in get_recoveries_for_user(first).values_list("pk", flat=True)


@pytest.mark.django_db
def test_missing_actor_receives_empty_financial_querysets():
    _financial_chain(
        User.objects.create_user(
            username="scope_owner", email="scope_owner@example.com", password="x"
        ),
        13,
    )
    assert not get_debts_for_user(None).exists()
    assert not get_terms_for_user(None).exists()
    assert not get_recoveries_for_user(None).exists()


@pytest.mark.django_db
def test_domain_list_all_permission_expands_only_its_own_receivables_scope():
    first = User.objects.create_user(
        username="scope_global", email="scope_global@example.com", password="x"
    )
    second = User.objects.create_user(
        username="scope_other", email="scope_other@example.com", password="x"
    )
    first_debt, _, _ = _financial_chain(first, 14)
    second_debt, _, _ = _financial_chain(second, 15)
    _grant(first, "debt.list_all")

    assert set(
        get_debts_for_user(first, include_global_read=True).values_list("pk", flat=True)
    ) == {
        first_debt.pk,
        second_debt.pk,
    }


@pytest.mark.django_db
def test_recovery_service_rejects_terms_outside_the_actor_scope_even_with_read_all():
    owner = User.objects.create_user(
        username="recovery_scope_owner",
        email="recovery_scope_owner@example.com",
        password="x",
    )
    other = User.objects.create_user(
        username="recovery_scope_other",
        email="recovery_scope_other@example.com",
        password="x",
    )
    _, foreign_term, _ = _financial_chain(other, 16)
    _grant(owner, "recovery.create")
    _grant(owner, "recovery.list_all")

    with pytest.raises(PermissionDenied):
        create_recovery(
            commercial=owner,
            term=foreign_term,
            amount=Decimal("10.00"),
            payment_mode="cash",
        )


@pytest.mark.django_db
def test_recovery_create_all_is_a_separate_explicit_write_grant():
    owner = User.objects.create_user(
        username="recovery_scope_global_creator",
        email="recovery_scope_global_creator@example.com",
        password="x",
    )
    other = User.objects.create_user(
        username="recovery_scope_global_target",
        email="recovery_scope_global_target@example.com",
        password="x",
    )
    foreign_debt, foreign_term, _ = _financial_chain(other, 17)
    _grant(owner, "recovery.create")
    _grant(owner, "recovery.create_all")

    recovery = create_recovery(
        commercial=owner,
        term=foreign_term,
        amount=Decimal("10.00"),
        payment_mode="cash",
    )

    assert recovery.pk is not None
    foreign_debt.refresh_from_db()
    foreign_term.refresh_from_db()
    portfolio = foreign_debt.sale.portfolio
    portfolio.refresh_from_db()
    assert foreign_debt.balance == Decimal("865.00")
    assert foreign_term.pay_amount == Decimal("35.00")
    assert portfolio.balance == Decimal("865.00")


@pytest.mark.django_db
def test_receivables_api_lists_only_records_in_the_actor_portfolio_scope():
    actor = User.objects.create_user(
        username="scope_api_actor", email="scope_api_actor@example.com", password="x"
    )
    other = User.objects.create_user(
        username="scope_api_other", email="scope_api_other@example.com", password="x"
    )
    own_debt, own_term, own_recovery = _financial_chain(actor, 18)
    foreign_debt, foreign_term, foreign_recovery = _financial_chain(other, 19)
    _grant(actor, "debt.list")
    _grant(actor, "term.list")
    _grant(actor, "recovery.list")

    client = APIClient()
    client.force_authenticate(user=actor)

    def response_ids(response):
        assert response.status_code == 200, response.data
        payload = response.data
        rows = payload.get("results", []) if isinstance(payload, dict) else payload
        return {row["id"] for row in rows}

    assert response_ids(client.get(reverse("debt-list"))) == {own_debt.pk}
    assert response_ids(client.get(reverse("term-list"))) == {own_term.pk}
    assert response_ids(client.get(reverse("recovery-list"))) == {own_recovery.pk}
    assert foreign_debt.pk not in response_ids(client.get(reverse("debt-list")))
    assert foreign_term.pk not in response_ids(client.get(reverse("term-list")))
    assert foreign_recovery.pk not in response_ids(client.get(reverse("recovery-list")))


@pytest.mark.django_db
def test_recovery_list_all_does_not_grant_cross_portfolio_update():
    actor = User.objects.create_user(
        username="recovery_scope_read_actor", email="recovery_scope_read_actor@example.com", password="x"
    )
    owner = User.objects.create_user(
        username="recovery_scope_read_owner", email="recovery_scope_read_owner@example.com", password="x"
    )
    _, _, foreign_recovery = _financial_chain(owner, 20)
    _grant(actor, "recovery.list_all")
    _grant(actor, "recovery.update")

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.patch(
        reverse("recovery-detail", kwargs={"pk": foreign_recovery.pk}),
        {"amount": "35.00"},
        format="json",
    )

    assert response.status_code == 405
    foreign_recovery.refresh_from_db()
    assert foreign_recovery.amount == Decimal("25.00")


@pytest.mark.django_db
def test_debt_list_all_does_not_grant_cross_portfolio_update():
    actor = User.objects.create_user(
        username="debt_scope_read_actor", email="debt_scope_read_actor@example.com", password="x"
    )
    owner = User.objects.create_user(
        username="debt_scope_read_owner", email="debt_scope_read_owner@example.com", password="x"
    )
    foreign_debt, _, _ = _financial_chain(owner, 21)
    _grant(actor, "debt.list_all")
    _grant(actor, "debt.update")

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.patch(
        reverse("debt-detail", kwargs={"pk": foreign_debt.pk}),
        {"month_duration": 6},
        format="json",
    )

    assert response.status_code == 405
    foreign_debt.refresh_from_db()
    assert foreign_debt.month_duration == 1


@pytest.mark.django_db
def test_term_list_all_does_not_grant_cross_portfolio_update():
    actor = User.objects.create_user(
        username="term_scope_read_actor", email="term_scope_read_actor@example.com", password="x"
    )
    owner = User.objects.create_user(
        username="term_scope_read_owner", email="term_scope_read_owner@example.com", password="x"
    )
    _, foreign_term, _ = _financial_chain(owner, 22)
    original_pay_amount = foreign_term.pay_amount
    _grant(actor, "term.list_all")
    _grant(actor, "term.update")

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.patch(
        reverse("term-detail", kwargs={"pk": foreign_term.pk}),
        {"pay_amount": "75.00"},
        format="json",
    )

    assert response.status_code == 405
    foreign_term.refresh_from_db()
    assert foreign_term.pay_amount == original_pay_amount
