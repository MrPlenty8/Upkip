"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { QuoteEditor } from "@/components/quote-editor";
import { useSession } from "@/components/session";
import { ActionButton, ActionForm, Facts, Loaded, PageHead, Reveal, Section, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { date, money, quantity } from "@/lib/format";
import type { QuoteVersion, StaffRfq, StockItem, SupplierRequest } from "@/lib/types";

function Editor({ v, onSaved }: { v: QuoteVersion; onSaved: (v: QuoteVersion) => void }) {
  const rfq = useApi<StaffRfq>(`/ops/rfqs/${v.rfq.id}`);
  const offers = useApi<SupplierRequest[]>(`/ops/rfqs/${v.rfq.id}/supplier-requests`);
  const stock = useApi<StockItem[]>("/ops/inventory");
  if (!rfq.data || !offers.data || !stock.data) return <p role="status">Loading…</p>;
  return <QuoteEditor rfq={rfq.data} offers={offers.data} stock={stock.data} version={v} onSaved={onSaved} />;
}

export default function QuoteDetail() {
  const { id } = useParams<{ id: string }>();
  const { me, can } = useSession();
  const [link, setLink] = useState("");
  const state = useApi<QuoteVersion>(`/ops/quotes/${id}`);
  const act = (name: string) => async (v: object = {}) => state.setData(await post<QuoteVersion>(`/ops/quotes/${id}/${name}`, v));
  return (
    <Loaded state={state}>{(v) => {
      const prepared = [v.created_by_id, v.submitted_by_id].includes(me.id);
      const mayApprove = can("quote.approve") && !prepared && (!v.needs_exception_approval || can("quote.approve_exception"));
      return (
        <>
          <PageHead title={`${v.ref} version ${v.version}`} back={[`/ops/rfqs/${v.rfq.id}`, `Request ${v.rfq.ref}`]}><Status value={v.status} /></PageHead>
          {v.review_note && v.status === "draft" && <div className="notice warn"><p>Sent back: {v.review_note}</p></div>}
          <Facts items={[["Customer", v.customer], ["Total", money(v.total, v.currency)], ["Our cost", money(v.total_cost, v.currency)], ["Margin", `${v.margin_pct}%`], ["Valid until", date(v.valid_until)], ["Expected delivery", date(v.expected_delivery)], ["Filled from", v.fulfillment_mode === "owned" ? "Our own stock" : "Bought after approval"]]} />
          {v.status === "pending_approval" && (
            <Section title="Approval">
              {v.approval_reasons.length > 0 && <div className="notice warn"><p>Finance must approve: {v.approval_reasons.join(". ")}.</p></div>}
              {mayApprove ? (
                <>
                  <ActionForm submit="Approve and send to customer" fields={[{ name: "note", label: "Note" }]} onSubmit={act("approve")} />
                  <Reveal title="Send back for changes"><ActionForm submit="Send back" fields={[{ name: "note", label: "What needs to change?", type: "textarea", required: true }]} onSubmit={act("reject")} /></Reveal>
                </>
              ) : <p>{prepared ? "Someone else must approve a quote you prepared." : "Waiting for an approver."}</p>}
            </Section>
          )}
          {v.status === "sent" && can("quote.manage") && (
            <Section title="Customer link">
              {link ? <p>Send this only to the customer: <a href={link}>{link}</a></p> : <ActionButton quiet action={async () => setLink((await post<{ url: string }>(`/ops/quotes/${id}/link`)).url)}>Show secure link</ActionButton>}
            </Section>
          )}
          <Section title="Lines">
            <Table caption="Quote lines" head={["Item", "Quantity", "Our unit cost", "Exchange rate", "Customer price", "Total"]} empty=""
              rows={v.lines.map((l) => [l.description, `${quantity(l.quantity)} ${l.unit}`, money(l.unit_cost, l.cost_currency), l.cost_currency === v.currency ? "Same currency" : quantity(l.fx_rate), money(l.unit_price, v.currency), money(l.line_total, v.currency)])} />
            <p style={{ marginTop: "0.75rem" }}>Freight: {money(v.freight_cost, v.currency)} cost, {money(v.freight_price, v.currency)} charged.</p>
          </Section>
          <Section title="Terms shown to the customer"><p className="pre">{v.assumptions || "None."}</p></Section>
          <Section title="Internal notes"><p className="pre">{v.internal_notes || "None."}</p></Section>
          {v.status === "draft" && can("quote.manage") && (
            <Section title="Next step">
              <ActionButton action={() => act("submit")()}>Submit for approval</ActionButton>
              <Reveal title="Edit this draft"><Editor v={v} onSaved={state.setData} /></Reveal>
            </Section>
          )}
          {["revision_requested", "expired"].includes(v.status) && <p>To quote again, prepare a new version on <Link href={`/ops/rfqs/${v.rfq.id}`}>request {v.rfq.ref}</Link>.</p>}
        </>
      );
    }}</Loaded>
  );
}
