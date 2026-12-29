"use client";

import Link from "next/link";
import { useState } from "react";
import { Filter } from "@/components/filter";
import { ActionForm, Facts, Loaded, PageHead, Reveal, Section, Status, useApi } from "@/components/ui";
import { call, post } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import type { StaffDirectory, StaffOrder } from "@/lib/types";

type Case = {
  id: string; ref: string; kind: string; severity: string; status: string; description: string; owner_role: string; owner: string | null; owner_id: string | null;
  next_action: string; communication_plan: string; due_at: string; overdue: boolean; resolution: string | null; order: { id: string; ref: string } | null;
};
const KINDS = ["stockout", "short_pick", "damaged_item", "wrong_item", "address_problem", "late_dispatch", "delivery_failure", "missing_documentation", "payment_mismatch", "other"];
const SEVERITIES: [string, string][] = ["low", "normal", "high", "critical"].map((s) => [s, label(s)]);

export default function Exceptions() {
  const [show, setShow] = useState("open");
  const state = useApi<Case[]>(`/ops/exceptions?status=${show}`);
  const people = useApi<StaffDirectory>("/ops/staff");
  const orders = useApi<StaffOrder[]>("/ops/orders");
  const staff = (people.data?.members ?? []).filter((m) => m.is_active).map((m): [string, string] => [m.user_id, `${m.name}, ${label(m.role)}`]);
  return (
    <>
      <PageHead title="Exceptions"><Filter value={show} onChange={setShow} options={["open", "resolved"]} /></PageHead>
      <Loaded state={state}>{(rows) => rows.length ? rows.map((c) => (
        <Section key={c.id} title={`${c.ref}: ${label(c.kind)}`} aside={<Status value={c.severity === "normal" || c.severity === "low" ? "info" : c.severity} text={label(c.severity)} />}>
          <p>{c.description}</p>
          <Facts items={[["Owner", c.owner ?? label(c.owner_role)], ["Due", <span key="d" className={c.overdue ? "overdue" : ""}>{dateTime(c.due_at)}</span>], ["Next action", c.next_action], ["Telling the customer", c.communication_plan], ["Order", c.order ? <Link key="o" href={`/ops/orders/${c.order.id}`}>{c.order.ref}</Link> : "None"]]} />
          {c.resolution && <p>Resolved: {c.resolution}</p>}
          {c.status === "open" && (
            <>
              <Reveal title="Update plan"><ActionForm submit="Save" fields={[{ name: "owner_id", label: "Owner", type: "select", value: c.owner_id ?? "", options: [["", "Keep as is"], ...staff] }, { name: "severity", label: "Severity", type: "select", required: true, value: c.severity, options: SEVERITIES }, { name: "next_action", label: "Next action", required: true, value: c.next_action }, { name: "communication_plan", label: "Telling the customer", required: true, value: c.communication_plan }]} onSubmit={async (v) => { await call("PATCH", `/ops/exceptions/${c.id}`, { ...v, owner_id: v.owner_id || null }); await state.reload(); }} /></Reveal>
              {c.order && <Reveal title="Tell the customer about a delay"><ActionForm submit="Send update" done="Sent" fields={[{ name: "body", label: "Message", type: "textarea", required: true, hint: "Customers see exactly this text." }]} onSubmit={(v) => post(`/ops/exceptions/${c.id}/notify-customer`, v)} /></Reveal>}
              <Reveal title="Resolve"><ActionForm submit="Resolve exception" fields={[{ name: "resolution", label: "What was done?", type: "textarea", required: true }]} onSubmit={async (v) => { await post(`/ops/exceptions/${c.id}/resolve`, v); await state.reload(); }} /></Reveal>
            </>
          )}
        </Section>
      )) : <p className="empty">No {show} exceptions.</p>}</Loaded>
      <Section title="Report an exception">
        <Reveal title="Report a problem"><ActionForm submit="Report" done="Reported" fields={[{ name: "kind", label: "Type", type: "select", required: true, options: KINDS.map((k) => [k, label(k)]) }, { name: "order_id", label: "Order", type: "select", value: "", options: [["", "No order"], ...(orders.data ?? []).map((o): [string, string] => [o.id, `${o.ref}, ${o.customer}`])] }, { name: "description", label: "What happened?", type: "textarea", required: true }]} onSubmit={async (v) => { await post("/ops/exceptions", { ...v, order_id: v.order_id || null }); await state.reload(); }} /></Reveal>
      </Section>
    </>
  );
}
