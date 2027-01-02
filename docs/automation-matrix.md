# Automation Matrix

| Trigger | Automated action | Human owner | Failure handling |
|---|---|---|---|
| RFQ submitted | Validate, create request, assign queue, send acknowledgement | Sales | Validation error queue |
| Website enquiry received | Check signature, create request, copy to Outreach | Sales | Website retries; repeats are ignored |
| RFQ incomplete | Ask for missing fields through portal/email/WhatsApp | Sales | Escalate after SLA |
| RFQ idle | Reminder to assigned staff | Sales manager | Escalate after threshold |
| Supplier RFQ created | Send supplier request and deadline | Sourcing | Retry, then manual queue |
| Supplier response received | Parse/store response, notify sourcing | Sourcing | Manual review for malformed data |
| Quote approved internally | Generate secure quote link | Account manager | Regenerate/manual send |
| Quote nearing expiry | Notify client and owner | Account manager | Escalate after expiry |
| Quote accepted | Freeze version, create order, create tasks | Operations | Transaction retry + exception |
| Order created | Issue a tracking number, open its ticket, make the invoice | Support, finance | Exception |
| Order ready | Create pick/pack queue | Warehouse lead | Aging alert |
| Pick completed | Create pack task and update customer timeline | Warehouse | Recount exception |
| Package dispatched | Notify customer and update portal | Shipping lead | Missing tracking exception |
| Tracking event received | Normalize event, update projection, notify if material | Shipping/support | Retry + dead-letter queue |
| Driver updates a delivery | Update tracking, notify the customer, store the photo | Shipping lead | Same update sent twice counts once |
| Delivery exception | Open exception case and ticket | Support/operations | Escalate by severity |
| Customer ticket opened | Classify, assign, start SLA | Support lead | Unassigned-ticket alert |
| Ticket near SLA breach | Notify owner and supervisor | Support lead | Escalation queue |
| Return approved | Create RMA and inspection task | Returns lead | Aging alert |
| Integration failure | Retry with backoff and preserve payload | Integration owner | Dead-letter + reconciliation |

## Messaging rules

- Always store consent, channel, timestamp, source, and opt-out state.
- Never send sensitive internal notes or supplier information through customer messaging.
- Use a secure portal link for documents and detailed order information.
- Treat WhatsApp and SMS as notification/action channels, not the canonical order database.
- Every outbound message has a delivery status and correlation ID.
- Every inbound reply is attached to the relevant client, order, or ticket when determinable; otherwise it enters an unassigned inbox.
