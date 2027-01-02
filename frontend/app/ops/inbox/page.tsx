"use client";

import { useSession } from "@/components/session";
import { ActionForm, Loaded, PageHead, Reveal, Section, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import type { Org } from "@/lib/types";

type Inbound = { id: string; channel: string; from: string; body: string; reason: string; created_at: string; possible_customer: { id: string; name: string } | null; possible_ticket: { ref: string; subject: string } | null };

export default function Inbox() {
  const { can } = useSession();
  const state = useApi<Inbound[]>("/ops/inbox");
  const orgs = useApi<Org[]>("/ops/customers");
  return (
    <>
      <PageHead title="Unassigned messages" />
      <p>Replies we could not match safely. Check who sent each one before you attach it.</p>
      <Loaded state={state}>{(rows) => rows.length ? rows.map((m) => (
        <Section key={m.id} title={`${label(m.channel)} from ${m.from}`} aside={<time dateTime={m.created_at}>{dateTime(m.created_at)}</time>}>
          <p className="pre notice">{m.body}</p>
          <p className="muted">{m.reason}.{m.possible_customer && ` This address belongs to someone at ${m.possible_customer.name}.`}{m.possible_ticket && ` Their latest order has ticket ${m.possible_ticket.ref} (${m.possible_ticket.subject}).`}</p>
          {can("message.manage") && (
            <>
              <Reveal title="Add to a ticket"><ActionForm submit="Add to ticket" fields={[{ name: "ticket_ref", label: "Ticket number", required: true, value: m.possible_ticket?.ref, hint: "For example TKT-2027-000012." }]} onSubmit={async (v) => { await post(`/ops/inbox/${m.id}/attach`, v); await state.reload(); }} /></Reveal>
              <Reveal title="Open a new ticket"><ActionForm submit="Open ticket" fields={[{ name: "org_id", label: "Customer", type: "select", required: true, value: m.possible_customer?.id, options: (orgs.data ?? []).map((o) => [o.id, o.name]) }, { name: "subject", label: "Subject", required: true }]} onSubmit={async (v) => { await post(`/ops/inbox/${m.id}/attach`, v); await state.reload(); }} /></Reveal>
              <Reveal title="Dismiss"><ActionForm submit="Dismiss message" danger fields={[{ name: "body", label: "Reason", required: true }]} onSubmit={async (v) => { await post(`/ops/inbox/${m.id}/dismiss`, v); await state.reload(); }} /></Reveal>
            </>
          )}
        </Section>
      )) : <p className="empty">No messages are waiting.</p>}</Loaded>
    </>
  );
}
