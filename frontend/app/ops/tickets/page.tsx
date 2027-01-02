"use client";

import Link from "next/link";
import { useState } from "react";
import { Filter } from "@/components/filter";
import { useSession } from "@/components/session";
import { ActionForm, Loaded, PageHead, Reveal, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import type { Org, StaffTicket } from "@/lib/types";

export default function Tickets() {
  const { can } = useSession();
  const [show, setShow] = useState("active");
  const state = useApi<StaffTicket[]>(`/ops/tickets${show === "mine" ? "?mine=true" : `?status=${show}`}`);
  const orgs = useApi<Org[]>(can("ticket.work") && can("customer.view") ? "/ops/customers" : null);
  return (
    <>
      <PageHead title="Tickets"><Filter value={show} onChange={setShow} options={["active", "mine", "waiting_customer", ["following", "Orders with nothing open"], "resolved"]} /></PageHead>
      <Loaded state={state}>{(rows) => (
        <Table caption="Ticket queue" head={["Ticket", "Subject", "Customer", "Priority", "Owner", "Deadline", "Next action"]} empty="No tickets here."
          rows={rows.map((t) => [<Link key="l" href={`/ops/tickets/${t.id}`}>{t.ref}</Link>, t.subject, t.customer, <Status key="p" value={t.priority === "normal" || t.priority === "low" ? "info" : t.priority} text={label(t.priority)} />, t.assignee ?? "Nobody",
            <Status key="s" value={t.sla.state} text={t.sla.due_at ? `${label(t.sla.state)}, ${dateTime(t.sla.due_at)}` : label(t.sla.state)} />, t.sla.next_action ?? "None"])} />
      )}</Loaded>
      {orgs.data && (
        <Reveal title="Open a ticket for a customer">
          <ActionForm submit="Open ticket" fields={[{ name: "org", label: "Customer", type: "select", required: true, options: orgs.data.map((o) => [o.id, o.name]) }, { name: "category", label: "Topic", type: "select", required: true, options: ["order_status", "delivery", "damaged_or_wrong_item", "return", "invoice", "quote", "other"].map((c) => [c, label(c)]) }, { name: "subject", label: "Subject", required: true }, { name: "body", label: "Message to the customer", type: "textarea", required: true }]}
            onSubmit={async ({ org, ...v }) => { await post(`/ops/tickets?org_id=${org}`, v); await state.reload(); }} />
        </Reveal>
      )}
    </>
  );
}
