"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { CARRIED_BY, carriedBy } from "@/components/carried-by";
import { useSession } from "@/components/session";
import { ActionButton, ActionForm, CopyButton, Documents, Facts, type FieldDef, Loaded, PageHead, Reveal, Section, Status, Table, useApi } from "@/components/ui";
import { call, post, upload } from "@/lib/api";
import { date, dateTime, isoDay, label, money, quantity } from "@/lib/format";
import type { StaffOrder, Supplier, SupplierRequest } from "@/lib/types";

const n = Number;
const FILES: FieldDef = { name: "files", label: "Files", type: "files", required: true };
type Props = { o: StaffOrder; set: (o: StaffOrder) => void };

function Purchasing({ o, set }: Props) {
  const { can } = useSession();
  const manage = can("procurement.manage") && o.status === "open";
  const suppliers = useApi<Supplier[]>(manage ? "/ops/suppliers" : null);
  const offers = useApi<SupplierRequest[]>(manage ? `/ops/rfqs/${o.rfq_id}/supplier-requests` : null);
  const bought = (line: string) => o.purchase_orders.filter((p) => p.status !== "cancelled").flatMap((p) => p.lines).filter((l) => l.order_line_id === line).reduce((s, l) => s + n(l.quantity), 0);
  const left = o.lines.filter((l) => bought(l.id) < n(l.quantity));
  return (
    <Section title="Purchase orders">
      {!o.purchase_orders.length && <p className="empty">Nothing has been bought yet.</p>}
      {o.purchase_orders.map((p) => (
        <div key={p.id} style={{ marginBottom: "1.25rem" }}>
          <h3>{p.ref} <Status value={p.status} /></h3>
          <p className="muted">{p.supplier && `${p.supplier}, `}expected {date(p.expected_date)}</p>
          <Table caption={`Lines of ${p.ref}`} head={["Item", "Ordered", "Received", "Unit cost"]} empty="" rows={p.lines.map((l) => [l.description, `${quantity(l.quantity)} ${l.unit}`, quantity(l.received), money(l.unit_cost, p.currency)])} />
          {manage && p.status === "draft" && <p style={{ marginTop: "0.75rem" }}><ActionButton action={async () => set(await post(`/ops/purchase-orders/${p.id}/send`))}>Send to supplier</ActionButton></p>}
          {can("task.work") && p.status === "sent" && o.status === "open" && (
            <Reveal title="Receive goods">
              <ActionForm submit="Record receipt" done="Received"
                fields={p.lines.filter((l) => n(l.received) < n(l.quantity)).map((l) => ({ name: l.id, label: `${l.description}: quantity received`, type: "number", min: "0", value: quantity(n(l.quantity) - n(l.received)).replaceAll("\u00a0", "") }))}
                onSubmit={async (v, _, key) => set(await post(`/ops/purchase-orders/${p.id}/receive`, { request_key: key, lines: p.lines.filter((l) => n(v[l.id]) > 0).map((l) => ({ line_id: l.id, quantity: v[l.id] })) }))} />
            </Reveal>
          )}
          {manage && ["draft", "sent"].includes(p.status) && <Reveal title="Cancel purchase order"><ActionForm danger submit="Cancel purchase order" fields={[{ name: "reason", label: "Reason", required: true }]} onSubmit={async (v) => set(await post(`/ops/purchase-orders/${p.id}/cancel`, v))} /></Reveal>}
        </div>
      ))}
      {manage && left.length > 0 && offers.data && (
        <Reveal title="Create a purchase order">
          <ActionForm submit="Create draft"
            fields={[
              { name: "supplier_id", label: "Supplier", type: "select", required: true, value: offers.data.find((r) => r.status === "responded")?.supplier.id, options: (suppliers.data ?? []).filter((s) => s.is_active).map((s) => [s.id, s.name]) },
              { name: "currency", label: "Currency", type: "select", required: true, value: offers.data.find((r) => r.currency)?.currency ?? "ZAR", options: [["ZAR", "ZAR"], ["USD", "USD"]] },
              { name: "expected_date", label: "Expected on", type: "date", required: true, min: isoDay(0), value: isoDay(14) },
              ...left.flatMap((l): FieldDef[] => [
                { name: `q-${l.id}`, label: `${l.description}: quantity`, type: "number", min: "0", value: String(n(l.quantity) - bought(l.id)) },
                { name: `c-${l.id}`, label: `${l.description}: unit cost`, type: "number", min: "0", value: offers.data!.flatMap((r) => r.lines).find((x) => x.description === l.description)?.unit_cost },
              ]),
            ]}
            onSubmit={async (v) => set(await post(`/ops/orders/${o.id}/purchase-orders`, { supplier_id: v.supplier_id, currency: v.currency, expected_date: v.expected_date, lines: left.filter((l) => n(v[`q-${l.id}`]) > 0).map((l) => ({ order_line_id: l.id, quantity: v[`q-${l.id}`], unit_cost: v[`c-${l.id}`] })) }))} />
        </Reveal>
      )}
    </Section>
  );
}

function Warehouse({ o, set }: Props) {
  const { can } = useSession();
  const work = can("task.work") && o.status === "open";
  const toPack = o.lines.filter((l) => n(l.picked) > n(l.packed));
  const toPick = o.lines.filter((l) => n(l.picked) < n(l.quantity));
  const unreserved = o.lines.some((l) => n(l.reserved) + n(l.shipped) < n(l.quantity));
  const ready = o.packages.filter((p) => p.status === "passed");
  return (
    <>
      <Section title="Pick and pack">
        <Table caption="Order lines" head={["Item", "Stock item", "Ordered", "Reserved", "Picked", "Packed", "Shipped"]} empty=""
          rows={o.lines.map((l) => [l.description, l.stock ? `${l.stock.sku}${l.stock.location ? `, ${l.stock.location}` : ""}` : "Not received yet", `${quantity(l.quantity)} ${l.unit}`, quantity(l.reserved), quantity(l.picked), quantity(l.packed), quantity(l.shipped)])} />
        {work && unreserved && o.lines.every((l) => l.stock) && <p style={{ marginTop: "1rem" }}><ActionButton action={async () => set(await post(`/ops/orders/${o.id}/reserve`))}>Reserve stock</ActionButton></p>}
        {work && toPick.some((l) => n(l.reserved) > 0) && (
          <Reveal title="Record picking">
            <ActionForm submit="Save picked quantities"
              fields={[...toPick.map((l): FieldDef => ({ name: l.id, label: `${l.description}: total picked`, type: "number", min: "0", value: String(n(l.reserved) + n(l.shipped)), hint: `Ordered ${quantity(l.quantity)}. Enter what you actually found.` })), { name: "note", label: "Note" }]}
              onSubmit={async (v) => set(await post(`/ops/orders/${o.id}/pick`, { note: v.note, lines: toPick.filter((l) => v[l.id] !== "").map((l) => ({ order_line_id: l.id, picked: v[l.id] })) }))} />
          </Reveal>
        )}
        {work && toPick.filter((l) => n(l.reserved) > n(l.picked) - n(l.shipped)).map((l) => (
          <Reveal key={l.id} title={`Release unpicked stock: ${l.description}`}><ActionForm submit="Release" fields={[{ name: "reason", label: "Reason", required: true, hint: "Use after a short pick, then correct the stock count." }]} onSubmit={async (v) => set(await post(`/ops/orders/${o.id}/lines/${l.id}/release`, v))} /></Reveal>
        ))}
        {work && toPack.length > 0 && (
          <Reveal title="Pack a package">
            <ActionForm submit="Create package" done="Packed"
              fields={[...toPack.map((l): FieldDef => ({ name: l.id, label: `${l.description}: quantity in this package`, type: "number", min: "0", value: String(n(l.picked) - n(l.packed)) })),
                { name: "weight_kg", label: "Weight in kg", type: "number", min: "0", required: true }, { name: "length_cm", label: "Length in cm", type: "number", min: "0", required: true },
                { name: "width_cm", label: "Width in cm", type: "number", min: "0", required: true }, { name: "height_cm", label: "Height in cm", type: "number", min: "0", required: true }]}
              onSubmit={async (v) => set(await post(`/ops/orders/${o.id}/packages`, { weight_kg: v.weight_kg, length_cm: v.length_cm, width_cm: v.width_cm, height_cm: v.height_cm, lines: toPack.filter((l) => n(v[l.id]) > 0).map((l) => ({ order_line_id: l.id, quantity: v[l.id] })) }))} />
          </Reveal>
        )}
      </Section>
      <Section title="Packages">
        {!o.packages.length && <p className="empty">No packages yet.</p>}
        {o.packages.map((p) => (
          <div key={p.id} style={{ marginBottom: "1.25rem" }}>
            <h3>{p.ref} <Status value={p.status} /></h3>
            <p>{p.lines.map((l) => `${quantity(l.quantity)} ${l.description}`).join(", ")}. {p.weight_kg && `${quantity(p.weight_kg)} kg. `}{p.length_cm && p.width_cm && p.height_cm && `${quantity(p.length_cm)} by ${quantity(p.width_cm)} by ${quantity(p.height_cm)} cm. `}Packed by {p.packed_by}{p.checked_by && `, checked by ${p.checked_by}`}.</p>
            {p.quality_note && <p>{p.quality_note}</p>}
            {p.documents.length > 0 && <Documents items={p.documents} base="ops" />}
            {work && p.status === "packed" && (
              <>
                <ActionButton action={async () => set(await post(`/ops/packages/${p.id}/quality`, {}))}>Pass quality check</ActionButton>
                <Reveal title="Report a problem"><ActionForm submit="Fail this package" danger fields={[{ name: "problem", label: "Problem", type: "select", required: true, options: [["damaged_item", "Damaged item"], ["wrong_item", "Wrong item"]] }, { name: "note", label: "Details", type: "textarea", required: true }]} onSubmit={async (v) => set(await post(`/ops/packages/${p.id}/quality`, v))} /></Reveal>
              </>
            )}
            {work && ["packed", "passed", "failed"].includes(p.status) && (
              <>
                <Reveal title="Add package photos"><ActionForm submit="Upload" fields={[FILES]} onSubmit={async (_, f) => set(await upload(`/ops/packages/${p.id}/photos`, undefined, f))} /></Reveal>
                <Reveal title="Void and repack"><ActionForm submit="Void package" danger fields={[{ name: "reason", label: "Reason", required: true }]} onSubmit={async (v) => set(await post(`/ops/packages/${p.id}/void`, v))} /></Reveal>
              </>
            )}
          </div>
        ))}
        {can("shipment.manage") && ready.length > 0 && (
          <Reveal title="Dispatch packages">
            <ActionForm submit="Dispatch"
              fields={[...ready.map((p): FieldDef => ({ name: p.id, label: p.ref, type: "checkbox", value: true })), ...CARRIED_BY]}
              onSubmit={async (v) => set(await post(`/ops/orders/${o.id}/shipments`, { package_ids: ready.filter((p) => v[p.id]).map((p) => p.id), ...carriedBy(v) }))} />
          </Reveal>
        )}
      </Section>
    </>
  );
}

/** For a small team: everything from receiving to dispatch in one go. */
function SendEverything({ o, set }: Props) {
  const { can } = useSession();
  if (!can("shipment.manage") || o.status !== "open" || o.lines.every((l) => n(l.shipped) >= n(l.quantity))) return null;
  return (
    <Reveal title="Send everything now">
      <p>Use this when all the goods are with you and ready to go. It records receiving, picking, packing, checking and dispatch in one step, and tells the customer.</p>
      <ActionForm submit="Send everything" done="Sent" fields={[...CARRIED_BY, { name: "weight_kg", label: "Total weight in kg", type: "number", min: "0" }]}
        onSubmit={async (v) => set(await post(`/ops/orders/${o.id}/send-everything`, { ...carriedBy(v), weight_kg: v.weight_kg || null }))} />
    </Reveal>
  );
}

function Driver({ o, s, set }: Props & { s: StaffOrder["shipments"][number] }) {
  const d = s.driver;
  const text = d?.url ? `Hello ${d.name}, this is your delivery ${s.ref} for order ${o.ref}. Open this link to see the address and update the customer: ${d.url}` : "";
  return (
    <>
      {d && <p>Driver: {d.name}{d.phone && `, ${d.phone}`}. {d.url ? "The private link below is only for this delivery." : "The private link is switched off."}</p>}
      {d?.url && (
        <div className="actions" style={{ marginBottom: "0.75rem" }}>
          <a className="button" target="_blank" rel="noreferrer" href={`https://wa.me/${(d.phone ?? "").replace(/\D/g, "")}?text=${encodeURIComponent(text)}`}>Send link to driver on WhatsApp</a>
          <CopyButton text={d.url}>Copy driver link</CopyButton>
          <ActionButton quiet action={async () => set(await post(`/ops/shipments/${s.id}/driver/stop`))}>Switch off link</ActionButton>
        </div>
      )}
      {s.status !== "delivered" && (
        <Reveal title={d ? "Change the driver" : "Give this to our own driver"}>
          <ActionForm submit="Save driver" fields={[{ name: "driver_name", label: "Driver's name", required: true }, { name: "driver_phone", label: "Driver's phone", type: "tel", hint: "With country code, for example +27 82 123 4567." }]}
            onSubmit={async (v) => set(await post(`/ops/shipments/${s.id}/driver`, { driver_name: v.driver_name, driver_phone: v.driver_phone || null }))} />
        </Reveal>
      )}
    </>
  );
}

function Shipments({ o, set }: Props) {
  const { can } = useSession();
  if (!o.shipments.length) return null;
  return (
    <Section title="Shipments">
      {o.shipments.map((s) => (
        <div key={s.id} style={{ marginBottom: "1.25rem" }}>
          <h3>{s.ref} <Status value={s.status} /></h3>
          <p>{s.carrier}, {s.tracking_number ? `tracking number ${s.tracking_number}` : <span className="overdue">no tracking number</span>}{s.expected_date && `, expected ${date(s.expected_date)}`}{s.received_by && `, received by ${s.received_by}`}</p>
          {can("shipment.manage") && <Driver o={o} s={s} set={set} />}
          <Table caption={`Tracking for ${s.ref}`} head={["When", "Status", "Place", "Internal note"]} empty="" rows={s.tracking.map((e) => [dateTime(e.occurred_at), label(e.status), e.location || "Not given", e.internal_note || "None"])} />
          <Documents items={s.documents} base="ops" />
          {can("shipment.manage") && (
            <>
              {s.status !== "delivered" && <Reveal title="Add a tracking update"><ActionForm submit="Save update" fields={[{ name: "status", label: "Status", type: "select", required: true, options: ["in_transit", "out_for_delivery", "delivered", "exception"].map((x) => [x, x === "exception" ? "Delivery problem" : label(x)]) }, { name: "location", label: "Place", hint: "Shown to the customer." }, { name: "internal_note", label: "Internal note", type: "textarea" }]} onSubmit={async (v) => set(await post(`/ops/shipments/${s.id}/tracking`, v))} /></Reveal>}
              {!s.tracking_number && <Reveal title="Set tracking number"><ActionForm submit="Save" fields={[{ name: "tracking_number", label: "Tracking number", required: true }]} onSubmit={async (v) => set(await call("PATCH", `/ops/shipments/${s.id}`, v))} /></Reveal>}
              <Reveal title="Add proof of delivery"><ActionForm submit="Upload" fields={[FILES]} onSubmit={async (_, f) => set(await upload(`/ops/shipments/${s.id}/proof`, undefined, f))} /></Reveal>
            </>
          )}
        </div>
      ))}
    </Section>
  );
}

export default function OrderDetail() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const state = useApi<StaffOrder>(`/ops/orders/${id}`);
  return (
    <Loaded state={state}>{(o) => {
      const props = { o, set: state.setData };
      const active = o.tasks.filter((t) => ["open", "blocked"].includes(t.status));
      return (
        <>
          <PageHead title={`${o.ref}: ${o.customer}`} back={["/ops/orders", "All orders"]}><Status value={o.status} /></PageHead>
          <Facts items={[["Customer sees", o.customer_status], ["Promised", date(o.promised_date)], ["Priority", label(o.priority)], ["Owner", o.owner ?? "Nobody"], ["Customer PO", o.po_number || "None"], ["Deliver to", o.delivery_address], ["Total", money(o.total, o.currency)]]} />
          <Section title="What to do now">
            <Table caption="Active tasks" head={["Task", "Status", "Who", "Due", "Next action"]} empty={o.status === "open" ? "No active tasks." : "This order has no open work."}
              rows={active.map((t) => [label(t.kind), <Status key="s" value={t.status} />, t.assignee ?? label(t.owner_role), <span key="d" className={t.overdue ? "overdue" : ""}>{dateTime(t.due_at)}</span>, t.next_action])} />
            {o.exceptions.filter((e) => e.status === "open").map((e) => <p key={e.id} className="notice bad"><Link href="/ops/exceptions">{e.ref}</Link>: {label(e.kind)}. {e.next_action}.</p>)}
            <SendEverything {...props} />
          </Section>
          <Section title="Customer">
            <p>Tracking page: <a href={o.tracking_url} target="_blank" rel="noreferrer">{o.tracking_code}</a>. It works without a login and shows no prices. <CopyButton text={o.tracking_url}>Copy tracking link</CopyButton></p>
            <Table caption="Tickets for this order" head={["Ticket", "About", "Status", "Messages"]} empty="No ticket yet."
              rows={o.tickets.map((t) => [<Link key="t" href={`/ops/tickets/${t.id}`}>{t.ref}</Link>, t.subject, <Status key="s" value={t.status} text={t.status === "following" ? "Nothing open" : undefined} />, t.messages])} />
          </Section>
          {o.fulfillment_mode === "procure" && <Purchasing {...props} />}
          <Warehouse {...props} />
          <Shipments {...props} />
          {can("invoice.view") && (
            <Section title="Invoices">
              {o.invoices.length ? <ul className="files">{o.invoices.map((i) => <li key={i.id}><Link href={`/ops/invoices/${i.id}`}>{i.ref}</Link> <Status value={i.status} /></li>)}</ul> : <p className="empty">No invoice yet.</p>}
              {can("invoice.manage") && o.status !== "cancelled" && !o.invoices.some((i) => i.status !== "void") && <Reveal title="Create an invoice"><ActionForm submit="Create draft invoice" fields={[{ name: "due_date", label: "Due date", type: "date", required: true, value: isoDay(30), min: isoDay(0) }]} onSubmit={async (v) => { await post(`/ops/orders/${id}/invoice`, v); await state.reload(); }} /></Reveal>}
            </Section>
          )}
          <Section title="Documents">
            <Documents items={o.documents} base="ops" />
            {(can("order.manage") || can("shipment.manage")) && <Reveal title="Add documents"><ActionForm submit="Upload" fields={[FILES, { name: "visible", label: "Show to the customer", type: "checkbox" }]} onSubmit={async (v, f) => state.setData(await upload(`/ops/orders/${id}/documents`, undefined, f, {}, { customer_visible: v.visible ? "true" : "false" }))} /></Reveal>}
          </Section>
          <Section title="History"><Table caption="Order history" head={["When", "What", "Who", "Customer sees"]} empty="" rows={o.events.map((e) => [dateTime(e.at), e.text, e.actor, e.customer_text ?? "Nothing"])} /></Section>
          {can("order.manage") && ["open", "delivered"].includes(o.status) && (
            <Section title="Manage">
              {o.status === "delivered" && <ActionButton action={async () => state.setData(await post(`/ops/orders/${id}/close`))}>Close order</ActionButton>}
              {o.status === "open" && (
                <>
                  <Reveal title="Change priority"><ActionForm submit="Save" fields={[{ name: "priority", label: "Priority", type: "select", required: true, value: o.priority, options: ["low", "normal", "high", "urgent"].map((p) => [p, label(p)]) }]} onSubmit={async (v) => state.setData(await call("PATCH", `/ops/orders/${id}`, v))} /></Reveal>
                  <Reveal title="Cancel order"><ActionForm danger submit="Cancel order" fields={[{ name: "reason", label: "Reason", type: "textarea", required: true }]} onSubmit={async (v) => state.setData(await post(`/ops/orders/${id}/cancel`, v))} /></Reveal>
                </>
              )}
            </Section>
          )}
        </>
      );
    }}</Loaded>
  );
}
