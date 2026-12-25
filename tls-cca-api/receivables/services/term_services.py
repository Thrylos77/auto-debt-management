"""Payment-schedule generation for legacy receivables."""

from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from dateutil.relativedelta import relativedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from receivables.models import Debt, Term, TermStatus

_CENT = Decimal("0.01")


def _term_dates(debt, count):
    """Return monthly due dates anchored on the selected first due day."""
    first_due = getattr(debt.sale, "first_due_date", None)
    if first_due:
        anchor = first_due
        first_term = first_due
    else:
        start = debt.start_date or timezone.localdate()
        anchor = start
        first_term = start + relativedelta(months=1)

    dates = []
    for index in range(count):
        target = first_term + relativedelta(months=index)
        last_day = monthrange(target.year, target.month)[1]
        dates.append(date(target.year, target.month, min(anchor.day, last_day)))
    return dates


@transaction.atomic
def generate_terms_for_debt(debt, amount):
    """Generate a complete installment schedule exactly once for a debt.

    Individual ``save()`` calls are deliberate: ``bulk_create`` bypasses the
    model signals used by django-simple-history and leaves the initial schedule
    absent from the financial history.
    """
    locked_debt = Debt.objects.select_for_update().get(pk=debt.pk)
    if Term.objects.filter(debt=locked_debt).exists():
        raise ValidationError("A payment schedule already exists for this debt.")

    try:
        total_amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({"amount": "A valid schedule amount is required."}) from exc
    if not total_amount.is_finite() or total_amount < 0:
        raise ValidationError({"amount": "Schedule amount cannot be negative."})
    if total_amount != total_amount.quantize(_CENT):
        raise ValidationError({"amount": "Schedule amount cannot have more than two decimal places."})

    duration = max(int(locked_debt.month_duration or 1), 1)
    monthly_amount = (total_amount / Decimal(duration)).quantize(
        _CENT,
        rounding=ROUND_HALF_UP,
    )

    remaining = total_amount
    for index, term_date in enumerate(_term_dates(locked_debt, duration)):
        except_amount = monthly_amount
        if index == duration - 1:
            except_amount = remaining.quantize(_CENT, rounding=ROUND_HALF_UP)

        Term.objects.create(
            debt=locked_debt,
            term_date=term_date,
            except_amount=except_amount,
            pay_amount=Decimal("0.00"),
            term_status=TermStatus.UNPAID,
        )
        remaining -= except_amount

    return monthly_amount
