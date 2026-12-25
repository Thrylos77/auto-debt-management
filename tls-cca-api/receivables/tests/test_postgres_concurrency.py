"""PostgreSQL-only concurrency checks for financial recovery posting."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from datetime import date
from threading import Barrier

import pytest
from django.db import close_old_connections, connection, connections
from rest_framework.exceptions import ValidationError

from crm.models import Portfolio
from receivables.models import Debt, DebtStatus, Recovery, Term
from receivables.services.recovery_services import create_recovery
from sales.models import CreditSale

pytestmark = pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="These tests validate PostgreSQL row locks; SQLite is not equivalent.",
)


def _post_recovery_concurrently(
    barrier, actor, term_id, key, amount=Decimal("60.00")
):
    close_old_connections()
    try:
        barrier.wait(timeout=10)
        create_recovery(
            commercial=actor,
            term=Term(pk=term_id),
            amount=amount,
            payment_mode="cash",
            idempotency_key=key,
        )
        return "posted"
    except ValidationError:
        return "rejected"
    finally:
        connections["default"].close()


@pytest.mark.django_db(transaction=True)
def test_concurrent_recoveries_cannot_overdraw_one_debt(new_user, new_customer):
    portfolio = Portfolio.objects.create(
        ref="PF_PG_RECOVERY_LOCK",
        commercial=new_user,
        balance=Decimal("100.00"),
    )
    sale = CreditSale.objects.create(
        customer=new_customer,
        commercial=new_user,
        portfolio=portfolio,
        total_amount=Decimal("100.00"),
        deposit=Decimal("0.00"),
        month_duration=1,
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

    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _post_recovery_concurrently,
                barrier,
                new_user,
                term.pk,
                f"pg-concurrency-{index}",
            )
            for index in range(2)
        ]
        outcomes = [future.result(timeout=30) for future in futures]

    debt.refresh_from_db()
    term.refresh_from_db()
    assert outcomes.count("posted") == 1
    assert outcomes.count("rejected") == 1
    assert debt.balance == Decimal("40.00")
    assert term.pay_amount == Decimal("60.00")
    assert Recovery.objects.filter(term=term).count() == 1
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("40.00")


@pytest.mark.django_db(transaction=True)
def test_concurrent_recoveries_on_different_debts_preserve_portfolio_aggregate(
    new_user, new_customer
):
    portfolio = Portfolio.objects.create(
        ref="PF_PG_SHARED_PORTFOLIO_LOCK",
        commercial=new_user,
        balance=Decimal("100.00"),
    )
    term_ids = []
    for index in range(2):
        sale = CreditSale.objects.create(
            customer=new_customer,
            commercial=new_user,
            portfolio=portfolio,
            total_amount=Decimal("50.00"),
            deposit=Decimal("0.00"),
            month_duration=1,
        )
        debt = Debt.objects.create(
            sale=sale,
            init_amount=Decimal("50.00"),
            balance=Decimal("50.00"),
            month_duration=1,
            regulation_mode="TEST",
            debt_status=DebtStatus.ONGOING,
        )
        term = Term.objects.create(
            debt=debt,
            term_date=date.today(),
            except_amount=Decimal("50.00"),
        )
        term_ids.append(term.pk)

    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _post_recovery_concurrently,
                barrier,
                new_user,
                term_id,
                f"pg-shared-portfolio-{index}",
                Decimal("30.00"),
            )
            for index, term_id in enumerate(term_ids)
        ]
        outcomes = [future.result(timeout=30) for future in futures]

    assert outcomes == ["posted", "posted"]
    portfolio.refresh_from_db()
    assert portfolio.balance == Decimal("40.00")
    assert Recovery.objects.filter(term__debt__sale__portfolio=portfolio).count() == 2
