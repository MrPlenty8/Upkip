"""Role to permission map. Every staff and portal endpoint names one permission."""

CUSTOMER_ROLES = {
    "client": {
        "portal.view", "portal.request", "portal.quote_decide", "portal.ticket",
        "portal.return", "portal.invoice", "portal.team",
    },
}

STAFF_ROLES = {
    "admin": {
        "staff.view", "alert.view", "audit.view", "cost.view", "user.manage",
        "rfq.view", "rfq.manage", "customer.view", "customer.manage", "supplier.view", "supplier.manage",
        "quote.view", "quote.manage", "quote.approve", "order.view", "order.manage", "procurement.manage",
        "inventory.view", "inventory.manage", "task.view", "task.work", "task.manage", "shipment.manage",
        "ticket.view", "ticket.work", "ticket.manage", "exception.view", "exception.manage",
        "return.view", "return.manage", "return.inspect", "invoice.view", "invoice.manage",
        "message.view", "message.manage", "failure.view", "failure.manage", "settings.manage",
    },
}

ROLES = CUSTOMER_ROLES | STAFF_ROLES


def permissions_for(role: str) -> set[str]:
    return ROLES.get(role, set())
