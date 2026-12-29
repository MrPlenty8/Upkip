# WhatsApp, SMS, Email, and Portal Design

## Providers

- WhatsApp: WhatsApp Business Platform integration, pending credentials and verified business setup.
- SMS: provider not selected yet; implement behind a provider-neutral adapter.
- Email: SMTP or transactional provider behind the same notification interface.

## Canonical system

The database and customer portal are the system of record. WhatsApp and SMS are controlled communication channels, not the order database.

## Outbound events

- RFQ received
- Missing information requested
- Quote ready
- Quote expiring
- Quote accepted
- Order confirmed
- Order packed
- Order dispatched
- Delivery delay
- Delivery exception
- Ticket reply
- Ticket SLA escalation
- Return approved
- Return received
- Order delivered

## Inbound actions

Support replies can identify a ticket by secure token, sender identity, or an explicit ticket number. If matching fails, the message enters an unassigned queue; it must never be attached to an order based only on a guessed name or phone number.

## Consent and safety

Store per-channel opt-in, opt-out, timestamp, source, and status. Provide STOP/unsubscribe behavior for SMS and a clear WhatsApp opt-out path. Do not send payment credentials, supplier details, internal notes, or sensitive documents in chat. Send secure portal links instead.

## Delivery state

Record queued, accepted by provider, delivered, failed, read where available, and opted out. Use retries with backoff and a dead-letter queue for permanent failures.
