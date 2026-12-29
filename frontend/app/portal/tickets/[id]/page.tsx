"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { ActionForm, Documents, Loaded, PageHead, Section, Status, Thread, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import type { Doc, Message } from "@/lib/types";

type Ticket = { ref: string; subject: string; status: string; status_label: string; order: { id: string; ref: string } | null; resolution_summary: string | null; about: string | null; messages: Message[]; documents: Doc[] };

export default function TicketDetail() {
  const { id } = useParams<{ id: string }>();
  const state = useApi<Ticket>(`/portal/tickets/${id}`);
  return (
    <div className="narrow">
      <Loaded state={state}>{(t) => (
        <>
          <PageHead title={t.subject} back={["/portal/tickets", "All tickets"]}><Status value={t.status} text={t.status_label} /></PageHead>
          <p>Ticket {t.ref}{t.order && <>, about <Link href={`/portal/orders/${t.order.id}`}>{t.order.ref}</Link></>}{t.about && `, ${t.about}`}</p>
          {t.resolution_summary && <div className="notice good"><p>{t.resolution_summary}</p></div>}
          <Section title="Conversation">
            <Thread messages={t.messages} me="customer" />
            <ActionForm submit={t.status === "resolved" ? "Reply and reopen" : "Send reply"} done="Sent" fields={[{ name: "body", label: "Your reply", type: "textarea", required: true }]}
              onSubmit={async (v) => state.setData(await post<Ticket>(`/portal/tickets/${id}/messages`, v))} />
          </Section>
          {t.documents.length > 0 && <Section title="Files"><Documents items={t.documents} base="portal" /></Section>}
        </>
      )}</Loaded>
    </div>
  );
}
