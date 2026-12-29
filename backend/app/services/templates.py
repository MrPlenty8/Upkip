"""Customer message texts. Only variables named here can ever reach a customer."""

import string

TEMPLATES: dict[str, tuple[str, str]] = {
    # event: (subject, body)
    "invite": ("You have been invited to Upkeep", "Hello {name},\n\nSet your password to open your Upkeep account:\n{link}\n\nThe link works once and expires in 7 days."),
    "reset": ("Reset your Upkeep password", "Hello {name},\n\nSet a new password here:\n{link}\n\nThe link expires in 1 hour. If you did not ask for this, ignore this message."),
    "rfq_received": ("We received your request {ref}", "Hello {name},\n\nWe received your request {ref}. Our team will review it and reply with a quote or questions."),
    "rfq_info_needed": ("We need more details for {ref}", "Hello {name},\n\nTo quote {ref} we need: {question}\n\nReply to this message or answer in your portal: {link}"),
    "quote_ready": ("Your quote {ref} is ready", "Hello {name},\n\nQuote {ref} is ready. It is valid until {valid_until}.\nReview it here: {link}"),
    "quote_expiring": ("Quote {ref} expires soon", "Hello {name},\n\nQuote {ref} expires on {valid_until}.\nReview it here: {link}"),
    "quote_accepted": ("Quote {ref} accepted", "Hello {name},\n\nThank you. You accepted quote {ref} and we created order {order_ref}."),
    "order_packed": ("Order {ref} is packed", "Hello {name},\n\nOrder {ref} is packed and waiting for dispatch."),
    "order_dispatched": ("Order {ref} is on its way", "Hello {name},\n\nWe dispatched {shipment} for order {ref}. Follow it in your portal: {link}"),
    "out_for_delivery": ("Order {ref} is out for delivery", "Hello {name},\n\n{shipment} for order {ref} is out for delivery today."),
    "delivery_problem": ("Delivery update for order {ref}", "Hello {name},\n\nThere is a problem delivering {shipment} for order {ref}. Our team is working on it and will update you: {link}"),
    "order_delivered": ("Order {ref} was delivered", "Hello {name},\n\nOrder {ref} was delivered. If anything is wrong, open a ticket: {link}"),
    "delivery_delay": ("Order {ref} is delayed", "Hello {name},\n\nOrder {ref} is delayed. {detail}"),
    "ticket_opened": ("We opened ticket {ref}", "Hello {name},\n\nWe opened ticket {ref}. Reply to this message with code {code}, or in your portal: {link}"),
    "ticket_reply": ("New reply on ticket {ref}", "Hello {name},\n\nThere is a new reply on ticket {ref}. Read it here: {link}\n\nTo answer from this message, include code {code}."),
    "ticket_resolved": ("Ticket {ref} is resolved", "Hello {name},\n\nTicket {ref} is resolved. Read the summary, or reply there to reopen it: {link}"),
    "return_approved": ("Return {ref} is approved", "Hello {name},\n\nReturn {ref} is approved. Instructions are in your portal: {link}"),
    "return_rejected": ("Return {ref} was not approved", "Hello {name},\n\nWe could not approve return {ref}. Read why in your portal: {link}"),
    "return_received": ("We received return {ref}", "Hello {name},\n\nWe received return {ref} and will inspect it."),
    "return_resolved": ("Return {ref} is resolved", "Hello {name},\n\nReturn {ref} is resolved. See the outcome in your portal: {link}"),
    "invoice_issued": ("Invoice {ref} is ready", "Hello {name},\n\nInvoice {ref} is ready. View it and pay in your portal: {link}"),
    "payment_received": ("We received your payment for {ref}", "Hello {name},\n\nWe received your payment for invoice {ref}. Thank you."),
    # Suppliers. Never name the customer here.
    "supplier_request": ("Price request {ref}", "Hello {name},\n\nPlease quote by {deadline}, using reference {ref}:\n\n{items}\n\nReply with unit price, currency, lead time and minimum quantity."),
    "supplier_po": ("Purchase order {ref}", "Hello {name},\n\nPlease supply under purchase order {ref}, expected by {expected}:\n\n{items}\n\nReply to confirm."),
}

# Account security and supplier business mail do not depend on customer consent.
ESSENTIAL = {"invite", "reset", "supplier_request", "supplier_po"}


def variables(event: str) -> set[str]:
    return {f for t in TEMPLATES[event] for _, f, _, _ in string.Formatter().parse(t) if f}


def render(event: str, values: dict[str, str], channel: str) -> tuple[str, str]:
    subject, body = (t.format(**values) for t in TEMPLATES[event])
    if channel == "sms":
        body = " ".join(body.split()) + " Reply STOP to opt out."
    elif channel == "whatsapp":
        body += "\n\nReply STOP to stop WhatsApp updates."
    return subject, body
