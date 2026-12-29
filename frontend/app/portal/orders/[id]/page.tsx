"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { PriceTable } from "@/components/quote";
import { ActionForm, Documents, Facts, Loaded, PageHead, Reveal, RouteLine, Section, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { date, dateTime, label, quantity } from "@/lib/format";
import type { Doc, PricedLine } from "@/lib/types";

type Order = {
  ref: string; status_label: string; promised_date: string | null; currency: string; total: string; freight: string; po_number: string;
  delivery_address: string; milestones: string[]; milestone: number | null;
  lines: (PricedLine & { id: string; returnable: string | number })[];
  shipments: { id: string; ref: string; carrier: string; tracking_number: string | null; status_label: string; expected_date: string | null; packages: { id: string; ref: string; weight_kg: string }[]; events: { status_label: string; occurred_at: string; location: string }[] }[];
  timeline: { at: string; text: string }[]; documents: Doc[];
  returns: { id: string; ref: string; status: string; note: string; resolution: string | null; lines: { description: string; quantity: string; unit: string }[] }[];
};

export default function OrderDetail() {
  const { id } = useParams<{ id: string }>();
  const state = useApi<Order>(`/portal/orders/${id}`);
  return (
    <Loaded state={state}>{(o) => {
      const returnable = o.lines.filter((l) => Number(l.returnable) > 0);
      return (
        <>
          <PageHead title={`Order ${o.ref}`} back={["/portal/orders", "All orders"]}>
            {o.milestone === null && <Status value={o.status_label.toLowerCase()} text={o.status_label} />}
            <Link className="button" href={`/portal/tickets?order=${id}`}>Get help with this order</Link>
          </PageHead>
          {o.milestone !== null && <RouteLine stops={o.milestones} current={o.milestone} />}
          <Facts items={[["Expected delivery", date(o.promised_date)], ["Your purchase order", o.po_number || "None"], ["Deliver to", o.delivery_address]]} />
          <Section title="Shipments">
            {!o.shipments.length && <p className="empty">Shipment details appear here once your order is dispatched.</p>}
            {o.shipments.map((s) => (
              <div key={s.id} style={{ marginBottom: "1.5rem" }}>
                <h3>{s.ref} <Status value={s.status_label.toLowerCase().replaceAll(" ", "_")} text={s.status_label} /></h3>
                <p>{s.carrier}{s.tracking_number && <>, tracking number <strong>{s.tracking_number}</strong></>}. {s.packages.length} package{s.packages.length === 1 ? "" : "s"}{s.expected_date && `, expected ${date(s.expected_date)}`}.</p>
                <Table caption={`Tracking for ${s.ref}`} head={["When", "Update", "Place"]} empty="" rows={s.events.map((e) => [dateTime(e.occurred_at), e.status_label, e.location || "Not given"])} />
              </div>
            ))}
          </Section>
          <Section title="Items"><PriceTable lines={o.lines} freight={o.freight} total={o.total} currency={o.currency} note="Prices exclude tax." /></Section>
          <Section title="Documents"><Documents items={o.documents} base="portal" /></Section>
          <Section title="History"><ul className="files">{o.timeline.map((e, i) => <li key={i}><time dateTime={e.at}>{dateTime(e.at)}</time> {e.text}</li>)}</ul></Section>
          {(o.returns.length > 0 || returnable.length > 0) && (
            <Section title="Returns">
              {o.returns.map((r) => (
                <div key={r.id} className="notice">
                  <h3>{r.ref} <Status value={r.status} /></h3>
                  <p>{r.lines.map((l) => `${quantity(l.quantity)} ${l.unit}: ${l.description}`).join(", ")}</p>
                  {r.resolution && r.resolution !== "none" && <p>Outcome: {label(r.resolution)}</p>}
                  {r.note && <p className="pre">{r.note}</p>}
                </div>
              ))}
              {returnable.length > 0 && (
                <Reveal title="Request a return">
                  <ActionForm submit="Request return" done="Requested"
                    fields={[
                      ...returnable.map((l) => ({ name: l.id, label: `${l.description}: quantity to return`, type: "number" as const, min: "0", hint: `Up to ${quantity(l.returnable)}.` })),
                      { name: "reason", label: "What is wrong?", type: "textarea", required: true },
                    ]}
                    onSubmit={async (v) => state.setData(await post<Order>(`/portal/orders/${id}/returns`, {
                      reason: v.reason, lines: returnable.filter((l) => Number(v[l.id]) > 0).map((l) => ({ order_line_id: l.id, quantity: v[l.id] })),
                    }))} />
                </Reveal>
              )}
            </Section>
          )}
        </>
      );
    }}</Loaded>
  );
}
