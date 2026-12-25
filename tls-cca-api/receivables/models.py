"""Receivables models with protected financial history and database invariants."""

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _
from simple_history.models import HistoricalRecords


class DebtStatus(models.TextChoices):
    NOT_STARTED = "not_started", _("Not Started")
    ONGOING = "ongoing", _("Ongoing")
    OVERDUE = "overdue", _("Overdue")
    PAID = "paid", _("Paid")


class TermStatus(models.TextChoices):
    UNPAID = "unpaid", _("Unpaid")
    PARTIALLY_PAID = "partially_paid", _("Partially Paid")
    PAID = "paid", _("Paid")
    PARTIALLY_OVERDUE = "partially_overdue", _("Partially Overdue")
    OVERDUE = "overdue", _("Overdue")


class RecoveryPaymentMode(models.TextChoices):
    CASH = "cash", _("Cash")
    CREDIT_CARD = "credit_card", _("Credit Card")
    BANK_TRANSFER = "bank_transfer", _("Bank Transfer")
    CHECK = "check", _("Check")
    OTHER = "other", _("Other")


class ProtectedFinancialQuerySet(models.QuerySet):
    """Prevent bulk writes that would bypass domain services and history."""

    def update(self, **kwargs):
        raise RuntimeError("Financial records must be changed through domain services.")

    def delete(self):
        raise RuntimeError("Financial history cannot be deleted through a queryset.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise RuntimeError("Financial records must be changed through domain services.")


class Debt(models.Model):
    """Credit balance created from an approved vehicle sale (legacy V08 bridge)."""

    sale = models.OneToOneField(
        "sales.CreditSale",
        on_delete=models.PROTECT,
        related_name="debts",
    )
    init_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    start_date = models.DateField(null=True, default=date.today)
    close_date = models.DateField(null=True, blank=True)
    monthly_payment = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    month_duration = models.PositiveIntegerField(default=1)
    regulation_mode = models.CharField(max_length=50)
    debt_status = models.CharField(
        max_length=20,
        choices=DebtStatus.choices,
        default=DebtStatus.ONGOING,
    )
    history = HistoricalRecords()
    objects = ProtectedFinancialQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if self.pk is not None:
            previous = type(self).objects.filter(pk=self.pk).values(
                "sale_id",
                "init_amount",
                "start_date",
                "month_duration",
                "regulation_mode",
                "monthly_payment",
            ).first()
            if previous:
                immutable_fields = (
                    "sale_id",
                    "init_amount",
                    "start_date",
                    "month_duration",
                    "regulation_mode",
                )
                changed = any(
                    previous[field] != getattr(self, field) for field in immutable_fields
                )
                monthly_payment_rewritten = (
                    previous["monthly_payment"] not in (None, Decimal("0.00"))
                    and previous["monthly_payment"] != self.monthly_payment
                )
                if changed or monthly_payment_rewritten:
                    raise ValidationError(
                        "Debt origin and initial financial terms are immutable. "
                        "Use a traceable compensating operation instead."
                    )
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "Debt"
        verbose_name_plural = "Debts"
        ordering = ["-start_date"]
        indexes = [models.Index(fields=["debt_status", "start_date"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(init_amount__gte=0),
                name="debt_init_nonneg_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(balance__gte=0),
                name="debt_balance_nonneg_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(balance__lte=models.F("init_amount")),
                name="debt_balance_lte_init_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(monthly_payment__gte=0),
                name="debt_monthly_nonneg_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(month_duration__gte=1),
                name="debt_duration_pos_ck",
            ),
        ]

    def clean(self):
        super().clean()
        if self.balance > self.init_amount:
            raise ValidationError({"balance": "Balance cannot exceed the initial amount."})

    def delete(self, *args, **kwargs):
        raise RuntimeError("Debt records are historical financial records and cannot be deleted.")

    def __str__(self):
        return f"Debt for sale #{self.sale.pk} ({self.balance}/{self.init_amount})"


class Term(models.Model):
    """Scheduled installment; paid amounts are maintained by recovery services."""

    debt = models.ForeignKey(Debt, on_delete=models.PROTECT, related_name="terms")
    term_date = models.DateField(null=True)
    except_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    pay_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    payment_date = models.DateTimeField(null=True, blank=True)
    term_status = models.CharField(
        max_length=20,
        choices=TermStatus.choices,
        default=TermStatus.UNPAID,
    )
    history = HistoricalRecords()
    objects = ProtectedFinancialQuerySet.as_manager()

    class Meta:
        verbose_name = "Term"
        verbose_name_plural = "Terms"
        ordering = ["term_date"]
        indexes = [models.Index(fields=["term_date", "term_status"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(except_amount__gte=0),
                name="term_except_nonneg_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(pay_amount__gte=0),
                name="term_pay_nonneg_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(pay_amount__lte=models.F("except_amount")),
                name="term_pay_lte_except_ck",
            ),
        ]

    def clean(self):
        super().clean()
        if self.pay_amount > self.except_amount:
            raise ValidationError({"pay_amount": "Paid amount cannot exceed the scheduled installment."})

    def save(self, *args, **kwargs):
        if self.pk is not None:
            previous = type(self).objects.filter(pk=self.pk).values(
                "debt_id", "term_date", "except_amount"
            ).first()
            if previous and any(
                previous[field] != getattr(self, field)
                for field in ("debt_id", "term_date", "except_amount")
            ):
                raise ValidationError(
                    "A scheduled installment's debt, due date and expected amount are immutable."
                )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Payment terms are financial history and cannot be deleted.")

    def __str__(self):
        return f"Term on {self.term_date} for debt #{self.debt_id}"


class Recovery(models.Model):
    """Immutable legacy recovery record; V09 will migrate this to payment transactions."""

    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="recoveries")
    commercial = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    recovery_date = models.DateTimeField(auto_now_add=True)
    payment_mode = models.CharField(
        max_length=50,
        choices=RecoveryPaymentMode.choices,
        default=RecoveryPaymentMode.CASH,
    )
    receipt = models.FileField(upload_to="receipts/", null=True, blank=True)
    idempotency_key = models.CharField(max_length=100, null=True, blank=True)
    history = HistoricalRecords()
    objects = ProtectedFinancialQuerySet.as_manager()

    class Meta:
        verbose_name = "Recovery"
        verbose_name_plural = "Recoveries"
        ordering = ["-recovery_date"]
        indexes = [models.Index(fields=["recovery_date"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="recovery_amount_pos_ck",
            ),
            models.UniqueConstraint(
                fields=["commercial", "idempotency_key"],
                condition=(models.Q(idempotency_key__isnull=False) & ~models.Q(idempotency_key="")),
                name="recovery_actor_idem_uq",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise RuntimeError("Recovery records are immutable; use a compensating financial operation.")
        if self.idempotency_key is not None:
            self.idempotency_key = self.idempotency_key.strip() or None
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Recovery records are immutable and cannot be deleted.")

    def __str__(self):
        return f"Recovery #{self.pk} - {self.amount} on {self.recovery_date}"
