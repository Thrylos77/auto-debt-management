""" Sales Models """

from django.db import models
from django.core.exceptions import ValidationError
from django.conf import settings
from django.core.validators import MinValueValidator
from simple_history.models import HistoricalRecords
from django.utils.translation import gettext_lazy as _

from crm.models import Customer, Portfolio

class CreditSaleQuerySet(models.QuerySet):
    """Force sale changes through save()/domain services so history is retained."""

    def update(self, **kwargs):
        raise RuntimeError("Credit sales must be changed through domain services.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise RuntimeError("Credit sales must be changed through domain services.")


class CreditSaleStatus(models.TextChoices):
    PENDING_APPROVAL = 'pending_approval', _('Pending Approval')
    APPROVED = 'approved', _('Approved')
    REJECTED = 'rejected', _('Rejected')
    CANCELLED = 'cancelled', _('Cancelled')

class CreditSale(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='sales')
    commercial = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='sales')
    portfolio = models.ForeignKey(
        Portfolio, on_delete=models.PROTECT,
        related_name='sales', null=True, blank=True,
        help_text="Portfolio this sale belongs to. If not set, commercial's first portfolio is used."
    )
    sale_date = models.DateTimeField(auto_now_add=True)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0,  validators=[MinValueValidator(0)])
    deposit = models.DecimalField(max_digits=12, decimal_places=2, default=0,  validators=[MinValueValidator(0)])
    month_duration = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    first_due_date = models.DateField(null=True, blank=True, help_text="Optional date of the first installment. If not set, the first term is due one month after the debt start date.")
    status = models.CharField(max_length=30, choices=CreditSaleStatus.choices, default=CreditSaleStatus.PENDING_APPROVAL)
    proof_doc = models.FileField(upload_to='docs/sales/', null=True, blank=True)
    history = HistoricalRecords()
    objects = CreditSaleQuerySet.as_manager()

    class Meta:
        verbose_name = "Credit sale"
        verbose_name_plural = "Credit sales"
        ordering = ['-sale_date']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_amount__gte=0),
                name="sale_total_nonneg_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(deposit__gte=0),
                name="sale_deposit_nonneg_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(deposit__lte=models.F("total_amount")),
                name="sale_deposit_lte_total_ck",
            ),
            models.CheckConstraint(
                condition=models.Q(month_duration__gte=1),
                name="sale_duration_pos_ck",
            ),
        ]

    def clean(self):
        super().clean()
        if self.deposit > self.total_amount:
            raise ValidationError({"deposit": "Deposit cannot exceed the total sale amount."})

    def save(self, *args, **kwargs):
        # Once a debt exists, its originating sale is financially locked.
        # V08 will replace this legacy CreditSale aggregate with Sale.
        if self.pk is not None:
            previous = type(self).objects.filter(pk=self.pk).values(
                "customer_id", "commercial_id", "portfolio_id", "total_amount",
                "deposit", "month_duration", "first_due_date",
            ).first()
            if previous:
                protected_fields = (
                    "customer_id", "commercial_id", "portfolio_id", "total_amount",
                    "deposit", "month_duration", "first_due_date",
                )
                changed = any(previous[field] != getattr(self, field) for field in protected_fields)
                if changed:
                    from django.apps import apps

                    Debt = apps.get_model("receivables", "Debt")
                    if Debt.objects.filter(sale_id=self.pk).exists():
                        raise ValidationError(
                            "An approved sale linked to a debt cannot be modified. "
                            "Use a future compensating business operation instead."
                        )
        # if no portfolio assigned, attempt to use first active portfolio of commercial
        if not self.portfolio and self.commercial:
            default_pf_qs = getattr(self.commercial, 'portfolios', None)
            if default_pf_qs:
                first_pf = default_pf_qs.filter(active=True).first()
                if first_pf:
                    self.portfolio = first_pf
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Sale #{self.pk or 'unsaved'} - {self.customer.display_name} ({self.total_amount})"