"""Sensitive business objects cannot be edited through Django Admin."""

import pytest
from django.contrib import admin
from django.test import RequestFactory

from audit.admin import AuditEventAdmin
from audit.models import AuditEvent
from configuration.admin import SystemSettingAdmin
from configuration.models import SystemSetting
from crm.admin import (
    CustomerAddressAdmin,
    CustomerAdmin,
    MoralPersonDetailAdmin,
    PhysicalPersonDetailAdmin,
    PortfolioAdmin,
    PortfolioTransferAdmin,
)
from crm.models import (
    Customer,
    CustomerAddress,
    MoralPersonDetail,
    PhysicalPersonDetail,
    Portfolio,
    PortfolioTransfer,
)
from receivables.admin import DebtAdmin, RecoveryAdmin, TermAdmin
from notifications.admin import (
    NotificationAdmin,
    NotificationDeliveryAdmin,
    NotificationPreferenceAdmin,
    NotificationTemplateAdmin,
)
from notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationTemplate,
)
from rbac.admin import (
    GroupAdmin,
    GroupMembershipAdmin,
    PermissionAdmin,
    RoleAdmin,
    RoleAssignmentAdmin,
)
from rbac.models import Group, GroupMembership, Permission, Role, RoleAssignment
from receivables.models import Debt, Recovery, Term
from sales.admin import CreditSaleAdmin
from sales.models import CreditSale
from users.admin import (
    AccountInvitationAdmin,
    CustomUserAdmin,
    PasswordResetChallengeAdmin,
    TwoFAChallengeAdmin,
    TwoFASetupAdmin,
    UserSecurityProfileAdmin,
    UserSessionAdmin,
)
from users.models import (
    AccountInvitation,
    PasswordResetChallenge,
    TwoFAChallenge,
    TwoFASetup,
    User,
    UserSecurityProfile,
    UserSession,
)
from vehicles.admin import (
    InventoryItemAdmin,
    InventorySessionAdmin,
    StockLocationAdmin,
    StockMovementAdmin,
    VehicleImageAdmin,
    VehiclePriceHistoryAdmin,
    VehicleReservationAdmin,
    VehicleUnitAdmin,
)
from vehicles.models import (
    InventoryItem,
    InventorySession,
    StockLocation,
    StockMovement,
    VehicleImage,
    VehiclePriceHistory,
    VehicleReservation,
    VehicleUnit,
)


@pytest.mark.django_db
def test_sensitive_business_admin_is_superuser_read_only():
    user = User.objects.create_superuser(
        username="admin_readonly_guard",
        email="admin_readonly_guard@example.com",
        password="x",
    )
    request = RequestFactory().get("/admin/")
    request.user = user

    protected_admins = (
        (Customer, CustomerAdmin),
        (CustomerAddress, CustomerAddressAdmin),
        (PhysicalPersonDetail, PhysicalPersonDetailAdmin),
        (MoralPersonDetail, MoralPersonDetailAdmin),
        (Portfolio, PortfolioAdmin),
        (PortfolioTransfer, PortfolioTransferAdmin),
        (VehicleUnit, VehicleUnitAdmin),
        (VehicleImage, VehicleImageAdmin),
        (VehiclePriceHistory, VehiclePriceHistoryAdmin),
        (StockLocation, StockLocationAdmin),
        (StockMovement, StockMovementAdmin),
        (VehicleReservation, VehicleReservationAdmin),
        (InventorySession, InventorySessionAdmin),
        (InventoryItem, InventoryItemAdmin),
        (CreditSale, CreditSaleAdmin),
        (Debt, DebtAdmin),
        (Term, TermAdmin),
        (Recovery, RecoveryAdmin),
        (User, CustomUserAdmin),
        (UserSecurityProfile, UserSecurityProfileAdmin),
        (UserSession, UserSessionAdmin),
        (TwoFASetup, TwoFASetupAdmin),
        (TwoFAChallenge, TwoFAChallengeAdmin),
        (AccountInvitation, AccountInvitationAdmin),
        (PasswordResetChallenge, PasswordResetChallengeAdmin),
        (Permission, PermissionAdmin),
        (Role, RoleAdmin),
        (Group, GroupAdmin),
        (RoleAssignment, RoleAssignmentAdmin),
        (GroupMembership, GroupMembershipAdmin),
        (SystemSetting, SystemSettingAdmin),
        (AuditEvent, AuditEventAdmin),
        (Notification, NotificationAdmin),
        (NotificationPreference, NotificationPreferenceAdmin),
        (NotificationTemplate, NotificationTemplateAdmin),
        (NotificationDelivery, NotificationDeliveryAdmin),
    )

    for model, admin_class in protected_admins:
        model_admin = admin_class(model, admin.site)
        assert model_admin.has_view_permission(request) is True
        assert model_admin.has_add_permission(request) is False
        assert model_admin.has_change_permission(request) is False
        assert model_admin.has_delete_permission(request) is False


@pytest.mark.django_db
def test_sensitive_business_admin_is_not_available_to_regular_staff():
    user = User.objects.create_user(
        username="staff_readonly_guard",
        email="staff_readonly_guard@example.com",
        password="x",
        is_staff=True,
        is_active=True,
    )
    request = RequestFactory().get("/admin/")
    request.user = user
    model_admin = CustomerAdmin(Customer, admin.site)
    assert model_admin.has_module_permission(request) is False
    assert model_admin.has_view_permission(request) is False
