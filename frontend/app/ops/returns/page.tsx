"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { ActionButton, ActionForm, Facts, type FieldDef, Loaded, PageHead, Reveal, Section, Status, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { label, quantity } from "@/lib/format";

type Return = {
  id: string; ref: string; status: string; customer: string; reason: string; customer_note: string; inspection_note: string; resolution: string | null; next_action: string;
  order: { id: string; ref: string }; lines: { id: string; description: string; quantity: string; unit: string; disposition: string | null }[];
};

export default function Returns() {
  const { can } = useSession();
  const state = useApi<Return[]>("/ops/returns");
  const act = (id: string, name: string, body?: object) => post(`/ops/returns/${id}/${name}`, body).then(state.reload);
  const note = (text: string): FieldDef => ({ name: "note", label: text, type: "textarea", required: true });
  return (
    <>
      <PageHead title="Returns" />
      <Loaded state={state}>{(rows) => rows.length ? rows.map((r) => (
        <Section key={r.id} title={`${r.ref}: ${r.customer}`} aside={<Status value={r.status} />}>
          <p>{r.reason}</p>
          <Facts items={[["Order", <Link key="o" href={`/ops/orders/${r.order.id}`}>{r.order.ref}</Link>], ["Items", r.lines.map((l) => `${quantity(l.quantity)} ${l.unit}: ${l.description}${l.disposition ? ` (${label(l.disposition).toLowerCase()})` : ""}`).join(", ")], ["Next action", r.next_action], ["Outcome", r.resolution ? label(r.resolution) : "Not decided"]]} />
          {r.inspection_note && <p>Inspection: {r.inspection_note}</p>}
          {r.status === "requested" && can("return.manage") && (
            <>
              <Reveal title="Approve"><ActionForm submit="Approve return" fields={[note("Instructions for the customer")]} onSubmit={(v) => act(r.id, "decide", { approve: true, note: v.note })} /></Reveal>
              <Reveal title="Reject"><ActionForm submit="Reject return" danger fields={[note("Reason for the customer")]} onSubmit={(v) => act(r.id, "decide", { approve: false, note: v.note })} /></Reveal>
            </>
          )}
          {r.status === "approved" && can("return.inspect") && <ActionButton action={() => act(r.id, "receive")}>Goods received</ActionButton>}
          {r.status === "received" && can("return.inspect") && (
            <Reveal title="Record inspection"><ActionForm submit="Save inspection" fields={[...r.lines.map((l): FieldDef => ({ name: l.id, label: `${l.description}: what happens to it?`, type: "select", required: true, options: [["restock", "Back into stock"], ["scrap", "Scrap"]] })), note("Internal findings")]} onSubmit={(v) => act(r.id, "inspect", { note: v.note, lines: r.lines.map((l) => ({ line_id: l.id, disposition: v[l.id] })) })} /></Reveal>
          )}
          {r.status === "inspected" && can("return.manage") && <Reveal title="Decide the outcome"><ActionForm submit="Resolve return" fields={[{ name: "resolution", label: "Outcome", type: "select", required: true, options: [["refund", "Refund"], ["credit", "Credit"], ["replacement", "Replacement"], ["none", "No action"]] }, note("Explanation for the customer")]} onSubmit={(v) => act(r.id, "resolve", v)} /></Reveal>}
        </Section>
      )) : <p className="empty">No returns.</p>}</Loaded>
    </>
  );
}
