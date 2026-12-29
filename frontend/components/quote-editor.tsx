"use client";

import { type FormEvent, useMemo, useState } from "react";
import { call, post } from "@/lib/api";
import { isoDay, money } from "@/lib/format";
import type { QuoteVersion, StaffRfq, StockItem, SupplierRequest } from "@/lib/types";
import { Field, FormError, useSubmit } from "./ui";

type Line = {
  key: number; description: string; quantity: string; unit: string; unit_price: string; unit_cost: string; cost_currency: string;
  fx_rate: string; supplier_request_id: string; inventory_item_id: string;
};

const CURRENCIES: [string, string][] = [["ZAR", "ZAR"], ["USD", "USD"]];

/** Create or edit a quote draft. The estimate is a guide; the server computes the real totals. */
export function QuoteEditor({ rfq, offers, stock, version, onSaved }: {
  rfq: Pick<StaffRfq, "id" | "currency" | "items">; offers: SupplierRequest[]; stock: StockItem[]; version?: QuoteVersion; onSaved: (v: QuoteVersion) => void;
}) {
  const [lines, setLines] = useState<Line[]>(() =>
    version
      ? version.lines.map((l, key) => ({ key, description: l.description, quantity: l.quantity, unit: l.unit, unit_price: l.unit_price, unit_cost: l.unit_cost, cost_currency: l.cost_currency, fx_rate: String(Number(l.fx_rate)), supplier_request_id: l.supplier_request_id ?? "", inventory_item_id: l.inventory_item_id ?? "" }))
      : rfq.items.map((i, key) => {
          // Start from the first offer that prices this item.
          const offer = offers.find((o) => o.status === "responded" && o.lines.some((l) => l.rfq_item_id === i.id));
          const cost = offer?.lines.find((l) => l.rfq_item_id === i.id)?.unit_cost ?? "";
          return { key, description: i.description, quantity: i.quantity, unit: i.unit, unit_price: "", unit_cost: cost, cost_currency: offer?.currency ?? rfq.currency, fx_rate: "1", supplier_request_id: offer?.id ?? "", inventory_item_id: "" };
        }));
  const [mode, setMode] = useState(version?.fulfillment_mode ?? "procure");
  const [currency, setCurrency] = useState(version?.currency ?? rfq.currency);
  const [freight, setFreight] = useState({ cost: version?.freight_cost ?? "0", price: version?.freight_price ?? "0" });
  const { busy, error, run } = useSubmit();
  const e = error?.fields ?? {};
  const change = (key: number, patch: Partial<Line>) => setLines(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  const estimate = useMemo(() => {
    const total = lines.reduce((s, l) => s + Number(l.quantity) * Number(l.unit_price), Number(freight.price));
    const cost = lines.reduce((s, l) => s + Number(l.quantity) * Number(l.unit_cost) * Number(l.fx_rate), Number(freight.cost));
    return Number.isFinite(total) && Number.isFinite(cost) && total > 0 ? { total, margin: ((total - cost) / total) * 100 } : null;
  }, [lines, freight]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (n: string) => String(data.get(n) ?? "").trim();
    const body = {
      fulfillment_mode: mode, currency, valid_until: text("valid_until"), expected_delivery: text("expected_delivery") || null,
      assumptions: text("assumptions"), internal_notes: text("internal_notes"), freight_cost: freight.cost || "0", freight_price: freight.price || "0",
      lines: lines.map((l) => ({ description: l.description, quantity: l.quantity, unit: l.unit, unit_price: l.unit_price, unit_cost: l.unit_cost, cost_currency: l.cost_currency, supplier_request_id: l.supplier_request_id || null, inventory_item_id: mode === "owned" ? l.inventory_item_id || null : null, fx_rate: l.cost_currency === currency ? "1" : l.fx_rate })),
    };
    await run(async () => onSaved(version ? await call<QuoteVersion>("PUT", `/ops/quotes/${version.id}`, body) : await post<QuoteVersion>(`/ops/rfqs/${rfq.id}/quote-versions`, body)));
  };

  const cell = (l: Line, i: number, name: keyof Line, title: string, numeric = false) => (
    <input aria-label={`${title}, line ${i + 1}`} aria-invalid={e[`lines.${i}.${name}`] ? true : undefined} value={String(l[name])} required
      inputMode={numeric ? "decimal" : undefined} onChange={(ev) => change(l.key, { [name]: ev.target.value })} />
  );

  return (
    <form className="form" style={{ maxWidth: "none" }} onSubmit={submit}>
      <FormError error={error} known={["valid_until"]} />
      <div className="pair">
        <div className="field"><label htmlFor="mode">Filled from</label>
          <select id="mode" value={mode} onChange={(ev) => setMode(ev.target.value as "owned" | "procure")}><option value="procure">Bought after approval</option><option value="owned">Our own stock</option></select></div>
        <div className="field"><label htmlFor="cur">Quote currency</label>
          <select id="cur" value={currency} onChange={(ev) => setCurrency(ev.target.value)}>{CURRENCIES.map(([v]) => <option key={v}>{v}</option>)}</select></div>
        <Field def={{ name: "valid_until", label: "Valid until", type: "date", required: true, min: isoDay(0), value: version?.valid_until ?? isoDay(14) }} error={e.valid_until} />
        <Field def={{ name: "expected_delivery", label: "Expected delivery", type: "date", value: version?.expected_delivery ?? "" }} error={e.expected_delivery} />
      </div>
      <div className="table-wrap" role="region" aria-label="Quote lines" tabIndex={0}>
        <table>
          <thead><tr><th>Item</th><th>Quantity</th><th>Unit</th><th>Our unit cost</th><th>Cost currency</th><th>Exchange rate</th><th>{mode === "owned" ? "Stock item" : "Offer"}</th><th>Customer unit price</th></tr></thead>
          <tbody>{lines.map((l, i) => (
            <tr key={l.key}>
              <td style={{ minWidth: "14rem" }}>{cell(l, i, "description", "Item")}</td><td>{cell(l, i, "quantity", "Quantity", true)}</td><td>{cell(l, i, "unit", "Unit")}</td>
              <td>{cell(l, i, "unit_cost", "Our unit cost", true)}</td>
              <td><select aria-label={`Cost currency, line ${i + 1}`} value={l.cost_currency} onChange={(ev) => change(l.key, { cost_currency: ev.target.value })}>{CURRENCIES.map(([v]) => <option key={v}>{v}</option>)}</select></td>
              <td>{l.cost_currency === currency ? <span className="muted">Same currency</span> : cell(l, i, "fx_rate", `${currency} per ${l.cost_currency}`, true)}</td>
              <td style={{ minWidth: "11rem" }}>{mode === "owned"
                ? <select aria-label={`Stock item, line ${i + 1}`} required value={l.inventory_item_id} onChange={(ev) => change(l.key, { inventory_item_id: ev.target.value })}><option value="">Choose…</option>{stock.map((s) => <option key={s.id} value={s.id}>{s.sku}, {Number(s.available)} free</option>)}</select>
                : <select aria-label={`Offer, line ${i + 1}`} value={l.supplier_request_id} onChange={(ev) => change(l.key, { supplier_request_id: ev.target.value })}><option value="">No offer</option>{offers.filter((o) => o.status === "responded").map((o) => <option key={o.id} value={o.id}>{o.supplier.name}</option>)}</select>}</td>
              <td>{cell(l, i, "unit_price", "Customer unit price", true)}</td>
            </tr>))}</tbody>
        </table>
      </div>
      <div className="pair">
        <div className="field"><label htmlFor="fc">Freight cost to us</label><input id="fc" inputMode="decimal" value={freight.cost} onChange={(ev) => setFreight({ ...freight, cost: ev.target.value })} /></div>
        <div className="field"><label htmlFor="fp">Freight charged to customer</label><input id="fp" inputMode="decimal" value={freight.price} onChange={(ev) => setFreight({ ...freight, price: ev.target.value })} /></div>
      </div>
      <Field def={{ name: "assumptions", label: "Terms shown to the customer", type: "textarea", value: version?.assumptions }} error={e.assumptions} />
      <Field def={{ name: "internal_notes", label: "Internal notes", type: "textarea", value: version?.internal_notes, hint: "Never shown to the customer." }} error={e.internal_notes} />
      {estimate && <p>Estimate: total {money(estimate.total.toFixed(2), currency)}, margin {estimate.margin.toFixed(1)}%.</p>}
      <div className="actions"><button disabled={busy}>{busy ? "Saving…" : "Save draft"}</button></div>
    </form>
  );
}
