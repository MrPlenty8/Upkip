# Manual acceptance checklist

Use a seeded local copy. Sign in to each account in a separate browser profile. Automated tests cover most of this; the point here is for the business to confirm it works the way people do.

## Request to order

- [ ] Send a public request with a drawing attached. A reference appears.
- [ ] Sales sees it with an owner, a due time and a next action, and links it to the right customer.
- [ ] Ask the customer a question. They answer in the portal.
- [ ] Sourcing requests a supplier price and records the offer.
- [ ] Prepare a quote. The preparer cannot approve it.
- [ ] A quote below the margin floor is flagged to the admin before approval.
- [ ] The customer opens the secure link, asks for a change, then accepts the new version with a purchase order file.
- [ ] Exactly one order exists.

## Fulfillment

- [ ] Stock order: pick, pack two packages, check both, dispatch, deliver.
- [ ] Bought order: create and send the purchase order, receive part of it, then the rest.
- [ ] Clients see no supplier, cost or internal note.
- [ ] Record a short pick. An exception opens, and the order can recover.
- [ ] Fail a quality check. The package cannot be dispatched until it is repacked.
- [ ] The customer's progress line matches reality at every step.

## Support, returns and money

- [ ] Open a ticket about one shipment. Support replies, adds an internal note and resolves it. The customer never sees the note.
- [ ] Record a delivery problem. An exception and a ticket open.
- [ ] Request, approve, receive, inspect and resolve a return.
- [ ] Issue an invoice, make a practice payment, and record a manual part payment on another invoice.

## Privacy

- [ ] As a second customer, paste the first customer's order address. It is not found.
- [ ] Look through every customer page and every fake message for supplier names, costs, margins and internal notes. There are none.

## Accessibility

- [ ] Complete a request and accept a quote with the keyboard only.
- [ ] Repeat with a screen reader and at 200% zoom.
