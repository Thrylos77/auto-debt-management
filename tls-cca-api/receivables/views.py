""" receivables/views.py"""

from rest_framework import mixins, status, views, viewsets
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema

from rbac.policies.permission_policy import AutoPermissionMixin
from .models import *
from .serializers import *
from .filters import DebtFilter, TermFilter, RecoveryFilter
from .services import debt_services
from .services.access_scope import (
    get_debts_for_user,
    get_recoveries_for_user,
    get_sales_scope,
    get_terms_for_user,
)

# Debts viewsets
@extend_schema(tags=["Debts"])
class DebtViewSet(AutoPermissionMixin, viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for managing debts (créances).
    Supports CRUD operations with filtering and permission-based access.
    """
    queryset = Debt.objects.all()
    resource = "debt"
    serializer_class = DebtSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = DebtFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Debt.objects.none()
        return get_debts_for_user(
            self.request.user, include_global_read=getattr(self, "action", None) in {"list", "retrieve"}
        )

@extend_schema(tags=["Debts"])
class DebtStatusUpdateView(AutoPermissionMixin, views.APIView):
    """
    View to trigger the daily update of Debt and Term statuses (ONGOING, OVERDUE).
    Should be called by a scheduler.
    """
    resource = "debt"
    permission_suffix = "update_status"  # Requires permission: debt.update_status
    serializer_class = DebtStatusUpdateSerializer

    def get_permission_code_map(self):
        return {'POST': f"{self.permission_suffix}"}

    @extend_schema(
        summary="Update financial debt statuses",
        request=DebtStatusUpdateSerializer,
        responses={
            200: DebtStatusUpdateResponseSerializer,
        },
    )
    def post(self, request, *args, **kwargs):
        # Validate input before triggering the status update
        serializer = DebtStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated_count = debt_services.update_financial_statuses()
        return Response({'detail': f'Statuses updated. {updated_count} debts marked as overdue.'}, status=status.HTTP_200_OK)

# Terms viewsets
@extend_schema(tags=["Terms"])
class TermViewSet(AutoPermissionMixin, viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for managing payment terms (échéances).
    Supports CRUD operations with filtering and permission-based access.
    """
    queryset = Term.objects.all()
    resource = "term"
    serializer_class = TermSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = TermFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Term.objects.none()
        return get_terms_for_user(
            self.request.user, include_global_read=getattr(self, "action", None) in {"list", "retrieve"}
        )

# Recoveries viewsets
@extend_schema(tags=["Recoveries"])
class RecoveryViewSet(
    AutoPermissionMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet for managing recoveries (recouvrements).
    Supports CRUD operations with filtering and permission-based access.
    """
    queryset = Recovery.objects.all()
    queryset = Recovery.objects.select_related(
        'commercial', 'term__debt__sale__customer__physical_detail', 'term__debt__sale__customer__moral_detail'
    )
    resource = "recovery"
    serializer_class = RecoverySerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = RecoveryFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Recovery.objects.none()
        return get_recoveries_for_user(
            self.request.user, include_global_read=getattr(self, "action", None) in {"list", "retrieve"}
        )


""" Historical ViewSets """
@extend_schema(tags=["Debts"])
class DebtHistoryViewSet(AutoPermissionMixin, viewsets.ReadOnlyModelViewSet):
    """
    Read-only ViewSet for viewing debt history (audit trail).
    """
    queryset = Debt.history.none()
    resource = "debt_history"
    serializer_class = HistoricalDebtSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset
        scoped_sale_ids = get_sales_scope(
            self.request.user,
            global_permission="debt.list_all",
        ).values_list("pk", flat=True)
        return Debt.history.model.objects.filter(
            sale_id__in=scoped_sale_ids
        ).order_by("-history_date")

@extend_schema(tags=["Terms"])
class TermHistoryViewSet(AutoPermissionMixin, viewsets.ReadOnlyModelViewSet):
    """
    Read-only ViewSet for viewing term history (audit trail).
    """
    queryset = Term.history.none()
    resource = "term_history"
    serializer_class = HistoricalTermSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset
        scoped_sale_ids = get_sales_scope(
            self.request.user,
            global_permission="term.list_all",
        ).values_list("pk", flat=True)
        return Term.history.model.objects.filter(
            debt__sale_id__in=scoped_sale_ids
        ).order_by("-history_date")

@extend_schema(tags=["Recoveries"])
class RecoveryHistoryViewSet(AutoPermissionMixin, viewsets.ReadOnlyModelViewSet):
    """
    Read-only ViewSet for viewing recovery history (audit trail).
    """
    queryset = Recovery.history.none()
    resource = "recovery_history"
    serializer_class = HistoricalRecoverySerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset
        scoped_sale_ids = get_sales_scope(
            self.request.user,
            global_permission="recovery.list_all",
        ).values_list("pk", flat=True)
        return Recovery.history.model.objects.filter(
            term__debt__sale_id__in=scoped_sale_ids
        ).order_by("-history_date")
