"""PostgreSQL-only concurrency checks for stock reservations and inventory scans."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import close_old_connections, connection, connections
from rest_framework.exceptions import ValidationError as DRFValidationError

from vehicles.models import (
    InventorySession,
    StockLocation,
    VehicleBrand,
    VehicleModel,
    VehicleUnit,
    VehicleVariant,
)
from vehicles.services import (
    create_inventory_session,
    create_vehicle_unit,
    record_inventory_item,
    receive_vehicle,
    reserve_vehicle,
    start_inventory,
)

pytestmark = pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="These tests validate PostgreSQL row locks; SQLite is not equivalent.",
)


def _concurrent_call(barrier, callback):
    close_old_connections()
    try:
        barrier.wait(timeout=10)
        callback()
        return "accepted"
    except (DjangoValidationError, DRFValidationError):
        return "rejected"
    finally:
        connections["default"].close()


def _create_stock_vehicle(actor, location, suffix):
    brand = VehicleBrand.objects.create(code=f"PG-BRAND-{suffix}", name=f"PG Brand {suffix}")
    model = VehicleModel.objects.create(
        brand=brand,
        code=f"PG-MODEL-{suffix}",
        name=f"PG Model {suffix}",
    )
    variant = VehicleVariant.objects.create(
        model=model,
        code=f"PG-VARIANT-{suffix}",
        name=f"PG Variant {suffix}",
    )
    vehicle = create_vehicle_unit(
        actor=actor,
        validated_data={"variant": variant, "current_price": Decimal("1000.00")},
    )
    receive_vehicle(vehicle=vehicle, location=location, actor=actor)
    return vehicle


@pytest.mark.django_db(transaction=True)
def test_concurrent_reservations_cannot_reserve_the_same_vehicle_twice(
    new_user,
    new_customer,
):
    location = StockLocation.objects.create(
        code="PG-RESERVATION-YARD",
        name="PostgreSQL Reservation Yard",
        type=StockLocation.TYPE_YARD,
    )
    vehicle = _create_stock_vehicle(new_user, location, "RESERVATION")
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _concurrent_call,
                barrier,
                lambda: reserve_vehicle(
                    vehicle=vehicle,
                    customer=new_customer,
                    actor=new_user,
                ),
            )
            for _ in range(2)
        ]
        outcomes = [future.result(timeout=30) for future in futures]

    vehicle.refresh_from_db()
    assert outcomes.count("accepted") == 1
    assert outcomes.count("rejected") == 1
    assert vehicle.status == VehicleUnit.STATUS_RESERVED
    assert vehicle.reservations.filter(status="ACTIVE").count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_inventory_scans_do_not_duplicate_unknown_reference(new_user):
    location = StockLocation.objects.create(
        code="PG-INVENTORY-YARD",
        name="PostgreSQL Inventory Yard",
        type=StockLocation.TYPE_YARD,
    )
    session = create_inventory_session(location=location, actor=new_user)
    start_inventory(session=session, actor=new_user)
    barrier = Barrier(2)

    def scan():
        return record_inventory_item(
            session=InventorySession(pk=session.pk),
            actor=new_user,
            scanned_reference="UNKNOWN-PG-REF-001",
            observed_location=location,
            observed_status=VehicleUnit.STATUS_IN_STOCK,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(_concurrent_call, barrier, scan) for _ in range(2)]
        outcomes = [future.result(timeout=30) for future in futures]

    assert outcomes.count("accepted") == 1
    assert outcomes.count("rejected") == 1
    assert session.items.filter(
        vehicle__isnull=True,
        scanned_reference__iexact="UNKNOWN-PG-REF-001",
    ).count() == 1
