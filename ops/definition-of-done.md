# Definition of Done

A workflow is complete only when:

- The happy path works end to end.
- Invalid input is rejected with a useful message.
- Authorization is tested for allowed and forbidden users.
- Changes are written to the audit log.
- Notifications are idempotent and retryable.
- Failed integrations enter a visible exception/dead-letter queue.
- Customer-facing text contains no supplier identity, internal cost, margin, or internal notes.
- Staff can see ownership, priority, due time, and next action.
- The workflow is covered by automated tests and a manual acceptance checklist.
- A restore or replay path exists for important records.
