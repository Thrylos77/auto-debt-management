"""Regression tests for CRM portfolio and history data isolation."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from crm.models import Customer, Portfolio, PortfolioTransfer
from crm.services.portfolio_services import create_portfolio_for_commercial
from rbac.models import Permission, Role, RoleAssignment
from users.models import User


def _grant(user, *codes):
    role, _ = Role.objects.get_or_create(name=f"CRM_SCOPE_{user.pk}")
    for code in codes:
        permission, _ = Permission.objects.get_or_create(code=code, label=code)
        role.permissions.add(permission)
    RoleAssignment.objects.get_or_create(user=user, role=role)


def _user(username):
    return User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password="x",
        is_active=True,
    )


@pytest.mark.django_db
def test_portfolio_list_and_detail_are_limited_to_the_current_commercial():
    actor = _user("crm_scope_portfolio_actor")
    other = _user("crm_scope_portfolio_other")
    own = create_portfolio_for_commercial(actor)
    foreign = create_portfolio_for_commercial(other)
    _grant(actor, "portfolio.list", "portfolio.view")

    client = APIClient()
    client.force_authenticate(user=actor)

    response = client.get(reverse("portfolio-list"))
    assert response.status_code == 200
    rows = response.data.get("results", response.data)
    assert {row["id"] for row in rows} == {own.pk}

    foreign_detail = client.get(reverse("portfolio-detail", kwargs={"pk": foreign.pk}))
    assert foreign_detail.status_code == 404


@pytest.mark.django_db
def test_portfolio_list_all_requires_a_separate_global_read_permission():
    actor = _user("crm_scope_global_portfolio_actor")
    first = _user("crm_scope_global_portfolio_first")
    second = _user("crm_scope_global_portfolio_second")
    own = create_portfolio_for_commercial(first)
    other = create_portfolio_for_commercial(second)
    _grant(actor, "portfolio.list", "portfolio.list_all")

    client = APIClient()
    client.force_authenticate(user=actor)

    response = client.get(reverse("portfolio-list-all"))
    assert response.status_code == 200
    rows = response.data.get("results", response.data)
    assert {row["id"] for row in rows} == {own.pk, other.pk}


@pytest.mark.django_db
def test_customer_and_portfolio_history_are_scoped_to_current_ownership():
    actor = _user("crm_scope_history_actor")
    other = _user("crm_scope_history_other")
    own_portfolio = create_portfolio_for_commercial(actor)
    foreign_portfolio = create_portfolio_for_commercial(other)
    own_customer = Customer.objects.create(
        phone="+24106000031",
        portfolio=own_portfolio,
    )
    foreign_customer = Customer.objects.create(
        phone="+24106000032",
        portfolio=foreign_portfolio,
    )
    _grant(actor, "customer_history.list", "portfolio_history.list")

    client = APIClient()
    client.force_authenticate(user=actor)

    customer_response = client.get(reverse("customer-histories-list"))
    assert customer_response.status_code == 200
    customer_rows = customer_response.data.get("results", customer_response.data)
    customer_phones = {row["phone"] for row in customer_rows}
    assert own_customer.phone in customer_phones
    assert foreign_customer.phone not in customer_phones

    portfolio_response = client.get(reverse("portfolio-histories-list"))
    assert portfolio_response.status_code == 200
    portfolio_rows = portfolio_response.data.get("results", portfolio_response.data)
    portfolio_refs = {row["ref"] for row in portfolio_rows}
    assert own_portfolio.ref in portfolio_refs
    assert foreign_portfolio.ref not in portfolio_refs


@pytest.mark.django_db
def test_portfolio_transfer_journal_is_scoped_to_current_portfolio_ownership():
    actor = _user("crm_scope_transfer_actor")
    other = _user("crm_scope_transfer_other")
    own = create_portfolio_for_commercial(actor)
    foreign = create_portfolio_for_commercial(other)
    own_entry = PortfolioTransfer.objects.create(
        portfolio=own,
        to_commercial=actor,
        reason="Own transfer history",
    )
    foreign_entry = PortfolioTransfer.objects.create(
        portfolio=foreign,
        to_commercial=other,
        reason="Foreign transfer history",
    )
    _grant(actor, "portfolio_transfer.list")

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.get(reverse("portfolio-transfer-list"))

    assert response.status_code == 200
    rows = response.data.get("results", response.data)
    transfer_ids = {row["id"] for row in rows}
    assert own_entry.pk in transfer_ids
    assert foreign_entry.pk not in transfer_ids


@pytest.mark.django_db
def test_global_customer_read_does_not_grant_cross_portfolio_update():
    actor = _user("crm_scope_customer_update_actor")
    other = _user("crm_scope_customer_update_owner")
    foreign_portfolio = create_portfolio_for_commercial(other)
    foreign_customer = Customer.objects.create(
        phone="+24106000051",
        portfolio=foreign_portfolio,
    )
    _grant(actor, "customer.list_all", "customer.update")

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.patch(
        reverse("customer-detail", kwargs={"pk": foreign_customer.pk}),
        {"phone": "+24106000052"},
        format="json",
    )

    assert response.status_code == 404
    foreign_customer.refresh_from_db()
    assert foreign_customer.phone == "+24106000051"


@pytest.mark.django_db
def test_global_portfolio_read_does_not_grant_cross_portfolio_update():
    actor = _user("crm_scope_portfolio_update_actor")
    other = _user("crm_scope_portfolio_update_owner")
    foreign = create_portfolio_for_commercial(other)
    _grant(actor, "portfolio.list_all", "portfolio.update")

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.patch(
        reverse("portfolio-detail", kwargs={"pk": foreign.pk}),
        {"description": "Unauthorized update"},
        format="json",
    )

    assert response.status_code == 404
    foreign.refresh_from_db()
    assert foreign.description != "Unauthorized update"
