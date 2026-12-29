# B2B Procurement & Fulfillment Platform

A private, quote-based B2B sourcing and fulfillment system.

## Operating model

- The public site is lead-generation and request-for-quote only.
- Customers do not purchase through a public ecommerce cart.
- Suppliers, supplier pricing, margins, and internal sourcing notes remain private.
- Company employees perform receiving, picking, packing, dispatch, and delivery updates.
- Customers use a secure portal to approve quotes, track orders, download documents, and open order-linked tickets.
- WhatsApp and SMS are notification and support channels with consent, opt-out, delivery tracking, and an email/portal fallback.

## First vertical slice

`RFQ submission -> internal review -> quote -> client approval -> order -> fulfillment task -> customer status -> ticket`

## Repository layout

```text
backend/   FastAPI API and domain modules
frontend/  Next.js customer and operations interfaces
docs/      operating rules, workflows, automation matrix
infra/     local and deployment infrastructure
ops/       runbooks and operating procedures
```

## Development rules

1. Use test-first vertical slices.
2. Keep commercial, fulfillment, shipment, ticket, and audit records separate.
3. Enforce organization and role authorization server-side.
4. Store raw integration events and normalized customer-visible events.
5. Never expose supplier identity, supplier cost, internal margin, or internal notes to customers.
6. Every automation must have an owner, retry behavior, failure queue, and audit record.
