""" SALES Serializers"""

from rest_framework import serializers
from django.core.exceptions import ValidationError as DjangoValidationError

from core.mixins.serializers import HistoricalChangesMixin
from crm.services.customer_services import can_create_sale_for_customer
from .models import CreditSale, CreditSaleStatus


class CreditSaleSerializer(serializers.ModelSerializer):
    """
    Serializer for the CreditSale model.
    """
    customer_display_name = serializers.CharField(source='customer.display_name', read_only=True)
    commercial_name = serializers.CharField(source='commercial.get_full_name', read_only=True)
    portfolio_name = serializers.CharField(source='portfolio.ref', read_only=True)

    class Meta:
        model = CreditSale
        fields = [
            'id', 
            'customer', 'customer_display_name',
            'commercial', 'commercial_name',
            'portfolio', 'portfolio_name',
            'sale_date', 
            'total_amount', 
            'deposit', 
            'month_duration', 
            'first_due_date', 
            'status', 
            'proof_doc'
        ]
        read_only_fields = (
            'sale_date',
            'commercial_name',
            'commercial',
            'portfolio',
            'portfolio_name',
            'status',
        )

    def validate_customer(self, customer):
        request = self.context.get("request")
        actor = getattr(request, "user", None)
        if not can_create_sale_for_customer(actor, customer):
            raise serializers.ValidationError(
                "You cannot create a sale for a customer outside your portfolio scope."
            )
        return customer

    def create(self, validated_data):
        # Automatically set the commercial to the user making the request
        validated_data['commercial'] = self.context['request'].user
        return super().create(validated_data)

    def validate(self, attrs):
        total_amount = attrs.get(
            "total_amount",
            getattr(self.instance, "total_amount", None),
        )
        deposit = attrs.get("deposit", getattr(self.instance, "deposit", None))
        if total_amount is not None and deposit is not None and deposit > total_amount:
            raise serializers.ValidationError(
                {"deposit": "Deposit cannot exceed the total sale amount."}
            )
        return attrs

    def update(self, instance, validated_data):
        for attribute, value in validated_data.items():
            setattr(instance, attribute, value)
        try:
            instance.save()
        except DjangoValidationError as exc:
            detail = getattr(exc, "message_dict", None) or exc.messages
            raise serializers.ValidationError(detail) from exc
        return instance

class ChangeCreditSaleStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=CreditSaleStatus.choices)


class HistoricalCreditSaleSerializer(serializers.ModelSerializer, HistoricalChangesMixin):
    """
    Serializer for the CreditSale history model.
    """
    customer_display_name = serializers.CharField(source='customer.display_name', read_only=True)
    commercial_name = serializers.CharField(source='commercial.get_full_name', read_only=True)
    portfolio_ref = serializers.CharField(source='portfolio.ref', read_only=True)

    class Meta:
        model = CreditSale.history.model
        fields = [
            'history_id', 'history_date', 'history_type_display', 'history_user', 'changes',
            'customer_display_name', 'commercial', 'commercial_name',
            'portfolio_ref', 'sale_date', 'total_amount', 
            'deposit', 'month_duration', 'first_due_date', 'status', 'proof_doc'
        ]