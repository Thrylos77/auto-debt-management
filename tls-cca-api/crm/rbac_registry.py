from rbac.registry.collector import PermissionDefinition

PERMISSIONS = (
    PermissionDefinition(
        code='customer.list', label='List customers'
    ),
    PermissionDefinition(
        code='customer.view', label='View a customer'
    ),
    PermissionDefinition(
        code='customer.create', label='Create a customer'
    ),
    PermissionDefinition(
        code='customer.update', label='Update a customer'
    ),
    PermissionDefinition(
        code='customer.delete', label='Delete a customer'
    ),
    PermissionDefinition(
        code='customer.activate', label='Activate a customer'
    ),
    PermissionDefinition(
        code='customer.deactivate', label='Deactivate a customer'
    ),
    PermissionDefinition(
        code='customer.suspend', label='Suspend a customer'
    ),
    PermissionDefinition(
        code='customer.block', label='Block a customer'
    ),
    PermissionDefinition(
        code='customer.archive', label='Archive a customer'
    ),
    PermissionDefinition(
        code='customer.timeline', label='View a customer activity timeline'
    ),
    PermissionDefinition(
        code='customer.duplicate_check', label='Check customer duplicates within assigned scope'
    ),
    PermissionDefinition(
        code='customer.duplicate_check_all', label='Check customer duplicates across all portfolios'
    ),
    PermissionDefinition(
        code='customer.list_all', label='View all customers from all commercials'
    ),
    PermissionDefinition(
        code='customer.lifecycle_all', label='Manage customer lifecycle across all portfolios'
    ),
    PermissionDefinition(
        code='customer_history.view', label='View history of a customer'
    ),
    PermissionDefinition(
        code='customer_history.list', label='List all customer histories'
    ),
    PermissionDefinition(
        code='customer.auto_customer_desactivation', label='Auto-deactivate inactive customers'
    ),
    PermissionDefinition(
        code='portfolio.list', label='List portfolios in the actor assigned scope'
    ),
    PermissionDefinition(
        code='portfolio.list_all', label='List portfolios across all commercial portfolios'
    ),
    PermissionDefinition(
        code='portfolio.view', label='View a portfolio'
    ),
    PermissionDefinition(
        code='portfolio.create', label='Create a portfolio'
    ),
    PermissionDefinition(
        code='portfolio.update', label='Update a portfolio'
    ),
    PermissionDefinition(
        code='portfolio.delete', label='Delete a portfolio'
    ),
    PermissionDefinition(
        code='portfolio.assign', label='Assign a portfolio to a commercial'
    ),
    PermissionDefinition(
        code='portfolio.transfer', label='Transfer a portfolio to another commercial'
    ),
    PermissionDefinition(
        code='portfolio_history.view', label='View history of a portfolio'
    ),
    PermissionDefinition(
        code='portfolio_history.list', label='List portfolio histories in the actor assigned scope'
    ),
    PermissionDefinition(
        code='portfolio_transfer.list', label='List portfolio transfer records in the actor assigned scope'
    ),
    PermissionDefinition(
        code='portfolio_transfer.view', label='View a portfolio transfer record in the actor assigned scope'
    ),
)
