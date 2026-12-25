"""Concurrency-safe scheduled debt and term status updates."""

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.utils import timezone

from core.events import debt_status_updated
from receivables.models import Debt, DebtStatus, Term, TermStatus


@transaction.atomic
def update_financial_statuses():
    """Refresh overdue states while preserving row locks and model history.

    Lock ordering is Debt → Term, matching recovery creation. Status changes
    are saved individually because QuerySet.update()/bulk_update() bypass
    django-simple-history.
    """
    today = timezone.localdate()

    debts = list(
        Debt.objects.filter(
            debt_status__in=[DebtStatus.NOT_STARTED, DebtStatus.ONGOING, DebtStatus.OVERDUE]
        )
        .select_for_update()
        .order_by("pk")
    )
    debt_by_id = {debt.pk: debt for debt in debts}

    changed_debts = []
    for debt in debts:
        changed_fields = []
        if debt.debt_status == DebtStatus.NOT_STARTED and debt.start_date and debt.start_date <= today:
            debt.debt_status = DebtStatus.ONGOING
            changed_fields.append("debt_status")

        if debt.debt_status == DebtStatus.ONGOING and debt.balance > 0:
            last_term_date = (
                Term.objects.filter(debt_id=debt.pk, term_date__isnull=False)
                .order_by("-term_date")
                .values_list("term_date", flat=True)
                .first()
            )
            if last_term_date:
                deadline = last_term_date
            elif debt.start_date:
                deadline = debt.start_date + relativedelta(months=max(debt.month_duration, 1))
            else:
                deadline = None

            if deadline and deadline < today:
                debt.debt_status = DebtStatus.OVERDUE
                if "debt_status" not in changed_fields:
                    changed_fields.append("debt_status")

        if changed_fields:
            debt.save(update_fields=changed_fields)
            changed_debts.append(debt)

    # Keep the same parent-first order as recovery_services.create_recovery.
    overdue_terms = list(
        Term.objects.select_for_update()
        .filter(
            debt_id__in=debt_by_id.keys(),
            term_date__lt=today,
            term_status__in=[TermStatus.UNPAID, TermStatus.PARTIALLY_PAID],
        )
        .order_by("debt_id", "pk")
    )
    for term in overdue_terms:
        if term.term_status == TermStatus.UNPAID:
            term.term_status = TermStatus.OVERDUE
        elif term.term_status == TermStatus.PARTIALLY_PAID:
            term.term_status = TermStatus.PARTIALLY_OVERDUE
        term.save(update_fields=["term_status"])

    if changed_debts:
        debt_status_updated.send(
            sender=Debt,
            updated_debts=changed_debts,
            overdue_count=sum(debt.debt_status == DebtStatus.OVERDUE for debt in changed_debts),
        )

    return sum(debt.debt_status == DebtStatus.OVERDUE for debt in changed_debts)
