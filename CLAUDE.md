# Upkeep

Build the complete B2B procurement and in-house fulfillment platform described in README.md, docs/, and ops/definition-of-done.md. The source came from the Hermes b2b-fulfillment-platform-foundation.zip. Read all of these files and inspect existing code before editing. The foundation is an early scaffold.

## Working method

- Implement working vertical slices with tests first. Keep a progress checklist in docs/implementation-status.md and update it as you finish each slice.
- Use the existing FastAPI, SQLAlchemy, PostgreSQL, Alembic, Redis, Next.js and TypeScript stack unless a documented technical reason requires a change.
- Make local setup reproducible with Docker Compose, migrations, seed data, environment examples and clear commands.
- Enforce tenant isolation and role permissions server-side. Test cross-tenant access and internal-field leakage. Separate internal records from customer-safe projections.
- Keep supplier identity, costs, margins and internal notes private. Store audit records for sensitive changes.
- Use idempotency, retry/backoff, durable failure queues, ownership and reconciliation for integrations and automations.
- Keep credentials out of Git. Use local environment variables and documented placeholders. Never invent payment or messaging credentials.
- Treat the payment provider identity, exact Congo market, tax and accounting rules as unresolved. Implement provider interfaces and local fakes while documenting decisions needed for production.
- Build accessible responsive public RFQ, customer portal and staff operations interfaces. Do not add a public checkout.
- Run tests and builds after each slice. Report actual results and remaining gaps. Do not mark untested work complete.

## Repository

The owner requests a private GitHub repository named Upkeep. Check the authenticated account and whether that repository already exists before creating it. If it exists, inspect its visibility and contents before using it. Never overwrite an unrelated repository. Create it as private if absent, and push only reviewed project files without secrets. If authentication is unavailable, continue local work and record the blocker. Do not deploy to production or send real customer messages or payments without explicit configuration and authorization.

## Starting point

Read KICKOFF.md and implement the milestones in order. Continue through the complete system, testing each slice and recording any external dependencies honestly.
