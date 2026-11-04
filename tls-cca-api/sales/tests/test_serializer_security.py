"""Regression tests for credit-sale customer write-scope enforcement."""

from types import SimpleNamespace

import pytest
from crm.models import Customer, Portfolio
from rbac.models import Permission, Role, RoleAssignment
from sales.serializers import CreditSaleSerializer
from users.models import User


def test_credit_sale_controlled_fields_are_read_only():
    serializer = CreditSaleSerializer()

    assert serializer.fields["commercial"].read_only is True
    assert serializer.fields["portfolio"].read_only is True
    assert serializer.fields["status"].read_only is True


def _grant(user, code):
    role, _ = Role.objects.get_or_create(name=f"SALE_SCOPE_{user.pk}_{code.replace('.', '_')}")
    permission, _ = Permission.objects.get_or_create(code=code, label=code)
    role.permissions.add(permission)
    RoleAssignment.objects.get_or_create(user=user, role=role)


@pytest.mark.django_db
def test_customer_list_all_does_not_allow_sale_creation_outside_portfolio():
    owner = User.objects.create_user(
        username="sale_scope_owner", email="sale_scope_owner@example.com", password="x"
    )
    other = User.objects.create_user(
        username="sale_scope_other", email="sale_scope_other@example.com", password="x"
    )
    portfolio = Portfolio.objects.create(ref="PF_SALE_SCOPE", commercial=other)
    customer = Customer.objects.create(phone="+24106000021", portfolio=portfolio)

    _grant(owner, "customer.list_all")
    _grant(owner, "creditsale.create")
    serializer = CreditSaleSerializer(
        data={"customer": customer.pk},
        context={"request": SimpleNamespace(user=owner)},
    )

    assert serializer.is_valid() is False
    assert "customer" in serializer.errors


@pytest.mark.django_db
def test_sale_create_all_is_separate_from_customer_list_all():
    owner = User.objects.create_user(
        username="sale_scope_global_owner",
        email="sale_scope_global_owner@example.com",
        password="x",
    )
    other = User.objects.create_user(
        username="sale_scope_global_other",
        email="sale_scope_global_other@example.com",
        password="x",
    )
    portfolio = Portfolio.objects.create(ref="PF_SALE_SCOPE_GLOBAL", commercial=other)
    customer = Customer.objects.create(phone="+24106000022", portfolio=portfolio)

    _grant(owner, "creditsale.create")
    _grant(owner, "creditsale.create_all")
    serializer = CreditSaleSerializer(
        data={"customer": customer.pk},
        context={"request": SimpleNamespace(user=owner)},
    )

    assert serializer.is_valid() is True
