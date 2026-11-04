""" sales/views.py """

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, OpenApiParameter

from rbac.policies.permission_policy import AutoPermissionMixin
from rbac.services.permission_resolver import PermissionResolver
from .models import *
from .serializers import *
from .services import creditsale_services
from .filters import CreditSaleFilter

@extend_schema(tags=["Credit-Sales"])
class CreditSaleViewSet(AutoPermissionMixin, viewsets.ModelViewSet):
    """

    """
    resource = "creditsale"
    serializer_class = CreditSaleSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = CreditSaleFilter
    # Approval/rejection (`change_status`) is intentionally a distinct permission
    # from editing (`creditsale.update`) to preserve segregation of duties.
    # `list_all` is limited to users holding `creditsale.list_all`.
    permission_code_map = {'change_status': 'change_status', 'list_all': 'list_all'}

    def get_queryset(self):
        # During OpenAPI generation there is no authenticated user.  Returning
        # an empty queryset keeps schema inspection independent from RBAC data.
        if getattr(self, "swagger_fake_view", False):
            return CreditSale.objects.none()

        actor = self.request.user
        if (
            getattr(self, "action", None) == "change_status"
            and (
                getattr(actor, "is_superuser", False)
                or PermissionResolver.has(actor, "creditsale.change_status_all")
            )
        ):
            return CreditSale.objects.all()
        return creditsale_services.get_sales_for_user(
            actor,
            include_global_read=getattr(self, "action", None) in {"list", "retrieve"},
        )

    @extend_schema(request=ChangeCreditSaleStatusSerializer, responses={200: None})
    @action(detail=True, methods=['post'], url_path='change-status')
    def change_status(self, request, pk=None):
        sale = self.get_object()
        serializer = ChangeCreditSaleStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        creditsale_services.update_credit_sale_status(
            sale,
            serializer.validated_data['status'],
            user=request.user,
        )
        return Response({'detail': 'Status updated successfully.'}, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='list_all')
    def list_all(self, request):
        """
        Lists all credit sales without restriction (Admin/Consultant view).
        Supports filtering.
        """
        queryset = CreditSale.objects.all().order_by("id")
        queryset = self.filter_queryset(queryset)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

@extend_schema(tags=["Credit-Sales"])
class CreditSaleHistoryViewSet(AutoPermissionMixin, viewsets.ReadOnlyModelViewSet):
    """
    
    """
    queryset = CreditSale.history.none()
    resource = "creditsale_history"
    serializer_class = HistoricalCreditSaleSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset
        scoped_sale_ids = creditsale_services.get_sales_for_user(
            self.request.user, include_global_read=True
        ).values_list("pk", flat=True)
        return CreditSale.history.model.objects.filter(
            id__in=scoped_sale_ids
        ).order_by("-history_date")