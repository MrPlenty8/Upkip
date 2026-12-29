# Operating Model

## Confirmed rules

- Public website: landing page and request-for-quote only.
- Customer purchase flow: quote approval or purchase-order submission, not public checkout.
- Fulfillment: performed by the company's own shipping/operations staff.
- Supplier confidentiality: supplier identity, costs, margins, and internal notes are private.
- Customer visibility: customers see their own quotes, orders, shipment milestones, documents, and tickets.
- Support: customers can create and reply to tickets through the portal; WhatsApp, SMS, and email provide notifications and guided replies.

## Default assumptions for the first build

These must be confirmed before accounting, tax, or production payment logic is added:

- Initial market/country: South Africa, with an initial client base primarily in Congo; additional countries later.
- Currency: support both ZAR and USD from the first release.
- Payment method after quote approval: invoice with a payment link. The user identified the provider as `YUCO`; public results indicate this may mean Yoco, but provider identity must be confirmed before integration.
- Inventory model: support both owned inventory and procure-after-approval, but enable one per order.
- Delivery model: internal shipping team records dispatch and tracking events; carrier integrations are added behind adapters.

## Roles

- Customer Admin
- Customer User
- Sales / Account Manager
- Sourcing Manager
- Warehouse / Shipping Staff
- Support Agent
- Operations Manager
- Finance / Approver
- System Administrator

## Customer-visible status

Quote submitted -> Sourcing -> Quote ready -> Awaiting approval -> Approved -> Preparing -> Packed -> Dispatched -> In transit -> Out for delivery -> Delivered -> Closed.

## Internal statuses

Internal workflows retain line, task, package, shipment, exception, return, and ticket states separately. Customer status is a derived projection and never the system of record.
