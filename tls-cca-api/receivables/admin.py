from django.contrib import admin

from core.admin import SensitiveReadOnlyAdmin
from .models import Debt, Term, Recovery

@admin.register(Debt)
class DebtAdmin(SensitiveReadOnlyAdmin):
    list_display = ('id','sale','init_amount','balance','start_date','debt_status')
    search_fields = ('sale__customer__email',)

@admin.register(Term)
class TermAdmin(SensitiveReadOnlyAdmin):
    list_display = ('id','debt','term_date','except_amount','pay_amount','term_status')
    list_filter = ('term_status',)

@admin.register(Recovery)
class RecoveryAdmin(SensitiveReadOnlyAdmin):
    list_display = ('id','term','commercial','amount','recovery_date','payment_mode')
    search_fields = ('commercial__username',)
