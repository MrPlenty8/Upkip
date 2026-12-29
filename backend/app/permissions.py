"""Role to permission map. Every staff and portal endpoint names one permission."""

CUSTOMER_ROLES = {
    "customer_admin": {
        "portal.view", "portal.request", "portal.quote_decide", "portal.ticket",
        "portal.return", "portal.invoice", "portal.team",
    },
    "customer_user": {"portal.view", "portal.request", "portal.ticket", "portal.return"},
}

_ALL_STAFF = {"staff.view", "order.view", "ticket.view", "exception.view", "exception.manage", "alert.view"}

STAFF_ROLES = {
    "sales": _ALL_STAFF | {
        "rfq.view", "rfq.manage", "customer.view", "customer.manage", "supplier.view", "cost.view",
        "quote.view", "quote.manage", "order.manage", "ticket.work", "inventory.view", "return.view",
        "invoice.view", "message.view",
    },
    "sourcing": _ALL_STAFF | {
        "rfq.view", "customer.view", "supplier.view", "supplier.manage", "cost.view", "quote.view",
        "quote.manage", "inventory.view", "task.view", "procurement.manage",
    },
    "warehouse": _ALL_STAFF | {
        "inventory.view", "inventory.manage", "task.view", "task.work", "shipment.manage", "return.view",
        "return.inspect",
    },
    "support": _ALL_STAFF | {
        "customer.view", "ticket.work", "ticket.manage", "return.view", "return.manage", "message.view",
        "message.manage", "task.view",
    },
    "ops_manager": _ALL_STAFF | {
        "rfq.view", "rfq.manage", "customer.view", "customer.manage", "supplier.view", "supplier.manage",
        "cost.view", "quote.view", "quote.manage", "quote.approve", "order.manage", "inventory.view",
        "inventory.manage", "task.view", "task.work", "task.manage", "procurement.manage", "shipment.manage",
        "ticket.work", "ticket.manage", "return.view", "return.manage", "return.inspect", "invoice.view",
        "message.view", "message.manage", "failure.view", "failure.manage", "audit.view",
    },
    "finance": _ALL_STAFF | {
        "rfq.view", "customer.view", "supplier.view", "cost.view", "quote.view", "quote.approve",
        "quote.approve_exception", "return.view", "invoice.view", "invoice.manage", "audit.view",
        "failure.view",
    },
}
STAFF_ROLES["sysadmin"] = set().union(*STAFF_ROLES.values()) | {"user.manage"}

ROLES = CUSTOMER_ROLES | STAFF_ROLES


def permissions_for(role: str) -> set[str]:
    return ROLES.get(role, set())
