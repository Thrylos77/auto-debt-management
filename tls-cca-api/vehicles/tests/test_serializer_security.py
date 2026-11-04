"""Field-level permissions for vehicle acquisition-cost information."""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from rest_framework import serializers

from rbac.models import Permission, Role, RoleAssignment
from vehicles.serializers.vehicle import VehicleUnitSerializer

User = get_user_model()


def _user_with_permission(username, code):
    user = User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password="x",
        is_active=True,
    )
    role = Role.objects.create(name=f"{username}_role")
    permission = Permission.objects.create(code=code, label=code)
    role.permissions.add(permission)
    RoleAssignment.objects.create(user=user, role=role)
    return user


@pytest.mark.django_db
def test_acquisition_cost_is_not_exposed_without_a_dedicated_permission():
    user = User.objects.create_user(
        username="vehicle_cost_hidden",
        email="vehicle_cost_hidden@example.com",
        password="x",
        is_active=True,
    )
    serializer = VehicleUnitSerializer(context={"request": SimpleNamespace(user=user)})
    assert serializer.fields["acquisition_cost"].write_only is True


@pytest.mark.django_db
def test_acquisition_cost_is_read_only_for_view_permission_only():
    user = _user_with_permission("vehicle_cost_view", "vehicle.view_acquisition_cost")
    serializer = VehicleUnitSerializer(context={"request": SimpleNamespace(user=user)})
    assert "acquisition_cost" in serializer.fields
    assert serializer.fields["acquisition_cost"].read_only is True


@pytest.mark.django_db
def test_acquisition_cost_write_requires_manage_permission():
    user = User.objects.create_user(
        username="vehicle_cost_write_denied",
        email="vehicle_cost_write_denied@example.com",
        password="x",
        is_active=True,
    )
    serializer = VehicleUnitSerializer(
        data={"acquisition_cost": "1500000.00"},
        context={"request": SimpleNamespace(user=user)},
        partial=True,
    )
    assert serializer.is_valid() is False
    assert "acquisition_cost" in serializer.errors


@pytest.mark.django_db
def test_acquisition_cost_is_writable_with_manage_permission():
    user = _user_with_permission("vehicle_cost_manage", "vehicle.manage_acquisition_cost")
    serializer = VehicleUnitSerializer(
        data={"acquisition_cost": "1500000.00"},
        context={"request": SimpleNamespace(user=user)},
        partial=True,
    )
    assert serializer.is_valid() is True
    assert serializer.validated_data["acquisition_cost"] == Decimal("1500000.00")
