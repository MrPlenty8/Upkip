"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useSession } from "@/components/session";
import { ActionForm, Documents, Facts, Loaded, PageHead, Reveal, Section, Status, Thread, useApi } from "@/components/ui";
import { call, post } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import type { StaffDirectory, StaffTicket } from "@/lib/types";

export default function TicketDetail() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const state = useApi<StaffTicket>(`/ops/tickets/${id}`);
  const people = useApi<StaffDirectory>(can("ticket.manage") ? "/ops/staff" : null);
  return (
    <Loaded state={state}>{(t) => (
      <>
        <PageHead title={`${t.ref}: ${t.subject}`} back={["/ops/tickets", "All tickets"]}><Status value={t.status} /></PageHead>
        <Facts items={[["Customer", t.customer], ["Topic", label(t.category)], ["Priority", label(t.priority)], ["Owner", t.assignee ?? "Nobody"],
          ["Deadline", <Status key="s" value={t.sla.state} text={t.sla.due_at ? `${label(t.sla.state)}, ${dateTime(t.sla.due_at)}` : label(t.sla.state)} />],
          ["Order", t.order ? <Link key="o" href={`/ops/orders/${t.order.id}`}>{t.order.ref}</Link> : "None"], ["About", t.about ?? (t.order ? "The whole order" : "General question")]]} />
        {t.resolution_summary && <div className="notice good"><p>{label(t.resolution_code ?? "")}: {t.resolution_summary}</p></div>}
        <div className="columns">
          <Section title="Conversation">
            <Thread messages={t.messages} me="staff" />
            {can("ticket.work") && t.status !== "resolved" && (
              <ActionForm submit="Send reply" done="Sent" fields={[{ name: "body", label: "Reply to the customer", type: "textarea", required: true }, { name: "wait", label: "Pause the deadline until they answer", type: "checkbox" }]}
                onSubmit={async (v) => state.setData(await post<StaffTicket>(`/ops/tickets/${id}/messages`, { body: v.body, wait_for_customer: v.wait === "yes" }))} />
            )}
          </Section>
          <div>
            <Section title="Actions">
              <Reveal title="Add an internal note"><ActionForm submit="Add note" done="Added" fields={[{ name: "body", label: "Note", type: "textarea", required: true, hint: "Customers never see this." }]} onSubmit={async (v) => state.setData(await post<StaffTicket>(`/ops/tickets/${id}/messages`, { body: v.body, internal: true }))} /></Reveal>
              {can("ticket.work") && t.status !== "resolved" && <Reveal title="Resolve"><ActionForm submit="Resolve ticket" fields={[{ name: "code", label: "Outcome", type: "select", required: true, options: t.resolution_codes.map((c) => [c, label(c)]) }, { name: "summary", label: "Summary for the customer", type: "textarea", required: true }]} onSubmit={async (v) => state.setData(await post<StaffTicket>(`/ops/tickets/${id}/resolve`, v))} /></Reveal>}
              {can("ticket.manage") && people.data && <Reveal title="Change owner or priority"><ActionForm submit="Save" fields={[{ name: "assignee_id", label: "Owner", type: "select", value: t.assignee_id ?? "", options: [["", "Keep as is"], ...people.data.members.filter((m) => m.is_active).map((m): [string, string] => [m.user_id, m.name])] }, { name: "priority", label: "Priority", type: "select", required: true, value: t.priority, options: ["low", "normal", "high", "urgent"].map((p) => [p, label(p)]) }]} onSubmit={async (v) => state.setData(await call<StaffTicket>("PATCH", `/ops/tickets/${id}`, { priority: v.priority, assignee_id: v.assignee_id || null }))} /></Reveal>}
            </Section>
            {t.documents.length > 0 && <Section title="Files"><Documents items={t.documents} base="ops" /></Section>}
          </div>
        </div>
      </>
    )}</Loaded>
  );
}
