# Core Workflows

## 1. Request to quote

1. Client submits RFQ with company, items, quantities, specifications, destination, required date, attachments, and contact consent.
2. System validates required fields and creates `REQ-YYYY-NNNNNN`.
3. CRM owner is assigned by territory/category/round-robin.
4. Client receives email + WhatsApp/SMS acknowledgement when consent exists.
5. Sourcing manager requests supplier pricing and records each supplier response.
6. Quote version is generated with cost, freight, margin, assumptions, validity, and expected dates.
7. Approver reviews quote according to margin/order-value rules.
8. Customer receives a secure quote link.
9. Customer accepts, declines, requests revision, or uploads a purchase order.
10. Accepted quote version is frozen and converted to an order.

## 2. Internal fulfillment

1. Order is split into fulfillment lines.
2. Inventory is reserved or procurement work is created.
3. Shipping staff receives a task queue ordered by promised date and priority.
4. Staff confirms picking, packing, quality check, and package creation.
5. Staff records dimensions, weight, photos, and tracking.
6. Dispatch event is recorded.
7. Customer status projection and notifications are updated.

## 3. Customer portal and tickets

1. Customer opens an order.
2. Customer sees safe status, dates, shipment data, documents, and prior messages.
3. Customer can open a ticket linked to the order, line, shipment, or package.
4. Ticket is categorized and assigned automatically.
5. SLA timer starts based on priority and business hours.
6. Staff replies through the operations console; customer receives portal, email, WhatsApp, or SMS notification according to consent and preference.
7. Internal notes remain invisible to the customer.
8. Ticket is resolved only with a resolution code and customer-facing summary.

## 4. Exceptions

Every exception has an owner, severity, next action, due time, and customer-communication plan.

Examples: stockout, short pick, damaged item, wrong item, address problem, late dispatch, delivery failure, missing documentation, return request, and refund/credit request.
