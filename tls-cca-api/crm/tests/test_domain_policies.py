"""Regression tests for CRM mutation policies."""

import pytest
from rest_framework.exceptions import PermissionDenied

from core.security import create_system_actor

from crm.models import Portfolio
from crm.services.portfolio_services import assign_portfolio
from rbac.models import Permission, Role, RoleAssignment
from users.models import User


def _grant(user, *codes):
    role, _ = Role.objects.get_or_create(name=f"POLICY_{user.pk}")
    for code in codes:
        permission, _ = Permission.objects.get_or_create(code=code, defaults={"label": code})
        role.permissions.add(permission)
    RoleAssignment.objects.get_or_create(user=user, role=role)


@pytest.mark.django_db
def test_portfolio_assignment_requires_domain_permission():
    actor = User.objects.create_user(
        username="portfolio-policy-actor",
        email="portfolio-policy-actor@example.com",
        password="x",
        is_active=True,
    )
    target = User.objects.create_user(
        username="portfolio-policy-target",
        email="portfolio-policy-target@example.com",
        password="x",
        is_active=True,
    )
    portfolio = Portfolio.objects.create(
        ref="PF_POLICY",
        commercial=actor,
    )

    with pytest.raises(PermissionDenied):
        assign_portfolio(
            portfolio,
            target,
            transferred_by=actor,
        )


def test_portfolio_assignment_policy_accepts_authorized_target(db):
    actor = User.objects.create_user(
        username="portfolio-policy-authorized",
        email="portfolio-policy-authorized@example.com",
        password="x",
        is_active=True,
    )
    target = User.objects.create_user(
        username="portfolio-policy-authorized-target",
        email="portfolio-policy-authorized-target@example.com",
        password="x",
        is_active=True,
    )
    _grant(actor, "portfolio.assign")

    portfolio = Portfolio.objects.create(
        ref="PF_POLICY_OK",
        commercial=target,
    )

    result = assign_portfolio(
        portfolio,
        actor,
        transferred_by=actor,
    )

    assert result.commercial_id == actor.id


@pytest.mark.django_db
def test_customer_timeline_policy_requires_permission_and_scope():
    from crm.models import Customer, Portfolio
    from crm.policies.customer_policy import CustomerPolicy

    owner = User.objects.create_user(
        username="timeline-policy-owner",
        email="timeline-policy-owner@example.com",
        password="x",
        is_active=True,
    )
    viewer = User.objects.create_user(
        username="timeline-policy-viewer",
        email="timeline-policy-viewer@example.com",
        password="x",
        is_active=True,
    )
    portfolio = Portfolio.objects.create(
        ref="PF_TIMELINE_POLICY",
        commercial=owner,
    )
    customer = Customer.objects.create(
        phone="1234567890",
        portfolio=portfolio,
    )

    assert CustomerPolicy.can_view_timeline(viewer, customer) is False

    _grant(viewer, "customer.timeline")
    assert CustomerPolicy.can_view_timeline(viewer, customer) is False
    assert CustomerPolicy.can_view_timeline(owner, customer) is False

    _grant(owner, "customer.timeline")
    assert CustomerPolicy.can_view_timeline(owner, customer) is True


def test_missing_actor_is_never_a_customer_authorization_grant(db):
    from crm.models import Customer
    from crm.policies.customer_policy import CustomerPolicy

    customer = Customer.objects.create(phone="1000000000")
    assert CustomerPolicy.has_scope(None, customer) is False
    assert CustomerPolicy.can_transition(None, customer, "customer.deactivate") is False
    assert CustomerPolicy.can_view_timeline(None, customer) is False


def test_system_actor_requires_the_exact_customer_permission(db):
    from crm.models import Customer
    from crm.policies.customer_policy import CustomerPolicy

    customer = Customer.objects.create(phone="1000000001")
    actor = create_system_actor(
        source="tests.crm.customer_lifecycle",
        reason="Run the automatic inactivity policy",
        permissions={"customer.deactivate"},
    )
    assert CustomerPolicy.can_transition(actor, customer, "customer.deactivate") is True
    assert CustomerPolicy.can_transition(actor, customer, "customer.archive") is False


@pytest.mark.django_db
def test_customer_list_all_is_read_only_and_does_not_grant_lifecycle_write():
    from crm.models import Customer, Portfolio
    from crm.policies.customer_policy import CustomerPolicy

    owner = User.objects.create_user(
        username="customer-read-all-owner",
        email="customer-read-all-owner@example.com",
        password="x",
        is_active=True,
    )
    reader = User.objects.create_user(
        username="customer-read-all-reader",
        email="customer-read-all-reader@example.com",
        password="x",
        is_active=True,
    )
    customer = Customer.objects.create(
        phone="1000000002",
        portfolio=Portfolio.objects.create(ref="PF_CUSTOMER_READ_ALL", commercial=owner),
    )
    _grant(reader, "customer.list_all", "customer.deactivate", "customer.timeline")

    assert CustomerPolicy.has_read_scope(reader, customer) is True
    assert CustomerPolicy.can_view_timeline(reader, customer) is True
    assert CustomerPolicy.has_write_scope(reader, customer) is False
    assert CustomerPolicy.can_transition(reader, customer, "customer.deactivate") is False


@pytest.mark.django_db
def test_customer_lifecycle_all_is_distinct_explicit_write_permission():
    from crm.models import Customer, Portfolio
    from crm.policies.customer_policy import CustomerPolicy

    owner = User.objects.create_user(
        username="customer-lifecycle-owner",
        email="customer-lifecycle-owner@example.com",
        password="x",
        is_active=True,
    )
    operator = User.objects.create_user(
        username="customer-lifecycle-operator",
        email="customer-lifecycle-operator@example.com",
        password="x",
        is_active=True,
    )
    customer = Customer.objects.create(
        phone="1000000003",
        portfolio=Portfolio.objects.create(ref="PF_CUSTOMER_LIFECYCLE_ALL", commercial=owner),
    )
    _grant(operator, "customer.lifecycle_all", "customer.deactivate")

    assert CustomerPolicy.can_transition(operator, customer, "customer.deactivate") is True


@pytest.mark.django_db
def test_customer_update_policy_does_not_inherit_global_read_permission():
    from crm.models import Customer, Portfolio
    from crm.policies.customer_policy import CustomerPolicy

    owner = User.objects.create_user(
        username="customer-update-owner",
        email="customer-update-owner@example.com",
        password="x",
        is_active=True,
    )
    reader = User.objects.create_user(
        username="customer-update-reader",
        email="customer-update-reader@example.com",
        password="x",
        is_active=True,
    )
    customer = Customer.objects.create(
        phone="1000000004",
        portfolio=Portfolio.objects.create(ref="PF_CUSTOMER_UPDATE", commercial=owner),
    )
    _grant(reader, "customer.list_all", "customer.update")

    assert CustomerPolicy.can_update(reader, customer) is False

