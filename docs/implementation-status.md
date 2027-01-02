# Implementation status

Last updated 2027-01-02. All ten kickoff milestones are built and work end to end with local fakes. **Upkip is not ready for production**: business decisions and live providers are outstanding.

## Audit of the original scaffold

The Hermes foundation had good operating documents, but its code was a health endpoint, a channel-selection function, three tests and a Compose file for PostgreSQL and Redis. It had no database models, authentication, business logic or pages.

## Milestones

- [x] 1. Infrastructure, configuration, migrations, CI
- [x] 2. Accounts, organizations, roles, permissions, audit log
- [x] 3. Public and portal requests, attachments, ownership, acknowledgements, staff queue
- [x] 4. Suppliers, offers, private costs, quote versions, approvals, secure acceptance, order conversion
- [x] 5. Stock, purchasing, reservations, tasks, pick, pack, quality, dispatch, tracking
- [x] 6. Customer status, documents, tickets, deadlines, exceptions, returns
- [x] 7. Message adapters, consent, inbound matching, receipts, retries, failure queue (fakes, plus an SMTP adapter not yet tried on a real server)
- [x] 8. Pro forma invoices, payment links, ZAR and USD, reconciliation (fake provider)
- [x] 9. Responsive public, customer and staff interfaces; browser tests; runbooks
- [x] 10. Review against the definition of done

Added after the milestones: the staff Today page shows every request from received to delivered, with stage counts, next step, owner and delays.
The same page opens with a "Do this next" list for the signed-in role, and the staff menu is grouped into six sections.

Automated: draft purchase orders on acceptance, reservation of new or freed stock, invoices, closing paid orders, low-stock flags. Not yet: reminders to clients and suppliers, automatic price requests.

## The complete order flow

| Step | What happens |
|---|---|
| Enquiry | The website sends it here, or to Outreach, which passes it on. Signed and safe to repeat. It becomes a request |
| Quote | Opens filled in from offers, stock or the last price, plus the usual markup and terms. One button saves and sends it; a flagged quote waits for approval |
| Acceptance | By link, without an account. Creates the order, its tracking number and its own ticket |
| Invoice | Made at acceptance or delivery, as set under Company details. Goes out by itself once bank details are filled in |
| Sending | Step by step, or "Send everything now" for a small team. By courier or own driver |
| Driver | A private link, no login: address, map, two status buttons, receiver's name and photo |
| Customer | Tracking page at `/t/TRK-...` without prices; replies land on the order's ticket |
| Messages | WhatsApp or email, sent automatically or listed ready-written under Ready messages |

## Roles

There are two roles, admin and client, at the owner's request. The earlier staff roles are gone, and with them the rule that a second person approves each quote. Restore separate roles before more than one person runs the operation.

## Test results

| Suite | Result | Covers |
|---|---|---|
| Backend | 180 passed | Real PostgreSQL: happy paths, bad input, every route's guard, tenant isolation, private-data leakage, concurrent acceptance and reservation, retries, replay |
| Browser | 12 passed | Request to paid delivery with a ticket; a customer with no account, from enquiry to the driver's photo; buying after approval; automated WCAG 2.2 AA checks and a 375 px layout check on every top-level page |
| Frontend unit | 5 passed | Money, quantities, dates, redirects |
| Restore drill | Passed in CI | Back up, destroy, restore, compare rows and file contents |
| Builds | Passed | Next.js production build; both container images in CI |

Docker is not installed on the development machine, so containers and the restore drill have run only in GitHub Actions.

## Decisions needed before production

| Decision | Until then |
|---|---|
| Payment provider. Is "YUCO" Yoco? Does it support USD and payers in Congo? | Fake provider only; live payments cannot be switched on |
| Which Congo: Republic of the Congo or the Democratic Republic of the Congo? | Country is free text; no customs or address rules |
| Tax and accounting: VAT, exports, numbering, credit notes | Invoices are pro forma and say tax is excluded |
| SMS provider, and a WhatsApp Business account with the approved template | No SMS. WhatsApp messages are written by the app and sent by a person |
| Approval limits (15% margin, ZAR 250,000, USD 15,000) | Starting values |
| Working hours, holidays and response times | Starting values; no holidays entered |
| Data retention and privacy law, including POPIA | Nothing is deleted automatically |
| Hosting, domain, backups and monitoring | Installed from [infra/vps](../infra/vps/README.md), updates itself after the checks pass; no monitoring |

## Known gaps

**Security, before launch**
- No two-factor sign-in for staff.
- Uploads are checked by type and content but not scanned for malware. Staff should treat attachments with care.
- No independent security review or penetration test.

**Integrations**
- Live SMS, payment and carrier adapters are not written. Their webhooks accept only Upkip's own signed format.
- The WhatsApp Cloud adapter has been tested against a stand-in, never against Meta. Pictures customers send there are not stored.
- The website's enquiry message is tested with the same format and signature, not yet from the live website.
- Email replies need an inbound email service that calls the webhook.
- Upkip has no way to erase a client's personal data yet. `python -m app.cli outreach-forget REQ-...` removes only the copy in the Outreach dashboard.
- Requests received while the Outreach connection is off are not sent later.
- Supplier offers are typed in by staff; supplier emails are not parsed.

**Features**
- Refunds, credits and replacements are recorded and alert the right team, but do not move money or create a new order.
- Sales owners are assigned by workload, not territory or category.
- Invalid requests are returned to the sender at once; there is no separate validation error queue.
- Messages about an order go to the person who made the request, not to everyone in the company.
- A driver's position is what the driver types, not live GPS.
- There is one stock location per item and no batch or serial tracking.
- English only. French is likely to matter for customers in Congo.
- Queues show up to 200 or 300 recent records and have no paging, except the audit log.

**Not verified**
- Load and performance, manual screen reader use, and browsers other than Chromium.
- The [acceptance checklist](../ops/acceptance-checklist.md) has not been walked through by the business.
