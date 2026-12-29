# Claude Code kickoff

Read CLAUDE.md and every source document in docs/ and ops/. Build Upkeep end to end from the Hermes foundation.

1. Audit the scaffold and write a gap analysis and implementation checklist. Establish local infrastructure, configuration, migrations, test commands and CI.
2. Implement authentication, organizations, memberships, staff roles, authorization and audit logging. Add tenant isolation tests.
3. Build public RFQ intake with validation, safe attachments, ownership and acknowledgements. Add the customer portal and internal RFQ queue.
4. Implement supplier sourcing, private costs and margins, quote versioning, internal approvals, secure customer acceptance, purchase orders and atomic order conversion.
5. Implement inventory and procure-after-approval paths, reservations, fulfillment tasks, pick/pack/quality checks, packages, dispatch and tracking.
6. Implement customer-safe status projections, documents, tickets, support replies, SLAs, exceptions, returns and resolution workflows.
7. Implement email, SMS and WhatsApp adapter interfaces with consent, opt-out, inbound matching, delivery state, retries and a visible failure queue. Use local fakes by default.
8. Add invoice and payment-link abstractions with ZAR and USD support. Keep live payment integration disabled until provider identity and accounting requirements are confirmed.
9. Complete responsive accessible customer and staff UI. Add end-to-end tests for the RFQ-to-delivery and ticket flows, security tests, operational runbooks, backup/restore instructions and acceptance checklists.
10. Review against ops/definition-of-done.md. Run all available tests and production builds, document any failures and outstanding external setup. Commit coherent changes and push to the private Upkeep repository when authorized authentication works.
