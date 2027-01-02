"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { QuoteEditor } from "@/components/quote-editor";
import { useSession } from "@/components/session";
import { ActionButton, ActionForm, Documents, Facts, Loaded, PageHead, Reveal, Section, Status, Table, Thread, useApi } from "@/components/ui";
import { call, post } from "@/lib/api";
import { date, dateTime, isoDay, label, money, quantity } from "@/lib/format";
import type { Org, QuoteDraft, QuoteVersion, StaffDirectory, StaffRfq, StockItem, Supplier, SupplierRequest } from "@/lib/types";

const PRIORITIES: [string, string][] = ["low", "normal", "high", "urgent"].map((p) => [p, label(p)]);

function Customer({ rfq, onChange }: { rfq: StaffRfq; onChange: (r: StaffRfq) => void }) {
  const orgs = useApi<Org[]>("/ops/customers");
  const link = (body: object) => post<StaffRfq>(`/ops/rfqs/${rfq.id}/customer`, body).then(onChange);
  return (
    <div className="notice warn">
      <h2>Which customer is this?</h2>
      <p>This came from the public form. Confirm who sent it before you share anything.{rfq.suggested_customer && ` The email address belongs to someone at ${rfq.suggested_customer.name}.`}</p>
      <ActionForm submit="Link customer"
        fields={[
          { name: "org_id", label: "Customer", type: "select", value: rfq.suggested_customer?.id ?? "", options: [["", `New customer: ${rfq.company_name}`], ...(orgs.data ?? []).map((o): [string, string] => [o.id, o.name])] },
          ...(rfq.contact_email ? [{ name: "invite", label: `Invite ${rfq.contact_email} to the portal`, type: "checkbox" as const, value: true, hint: "Not needed: every message has a link that works without an account." }] : []),
        ]}
        onSubmit={(v) => link({ org_id: v.org_id || null, invite_contact: v.invite === "yes" })} />
    </div>
  );
}

function Sourcing({ rfq, requests, reload }: { rfq: StaffRfq; requests: SupplierRequest[]; reload: () => Promise<unknown> }) {
  const { can } = useSession();
  const suppliers = useApi<Supplier[]>(can("supplier.manage") ? "/ops/suppliers" : null);
  const free = (suppliers.data ?? []).filter((s) => s.is_active && !requests.some((r) => r.supplier.id === s.id));
  return (
    <Section title="Supplier offers">
      {!requests.length && <p className="empty">No price requests sent yet.</p>}
      {requests.map((r) => (
        <div key={r.id} style={{ marginBottom: "1.25rem" }}>
          <h3>{r.supplier.name} <Status value={r.overdue ? "overdue" : r.status} /></h3>
          <p className="muted">{r.ref}, answer due {date(r.deadline)}{r.freight_cost && `, freight ${money(r.freight_cost, r.currency)}`}{r.notes && `. ${r.notes}`}</p>
          {r.lines.length > 0 && <Table caption={`Offer from ${r.supplier.name}`} head={["Item", "Unit cost", "Lead time", "Minimum"]} empty=""
            rows={r.lines.map((l) => [l.description, money(l.unit_cost, r.currency), l.lead_time_days === null ? "Not given" : `${l.lead_time_days} days`, l.minimum_quantity ? quantity(l.minimum_quantity) : "None"])} />}
          {can("supplier.manage") && r.status !== "declined" && (
            <Reveal title={r.lines.length ? "Correct this offer" : "Record their offer"}>
              <ActionForm submit="Save offer"
                fields={[
                  { name: "currency", label: "Currency", type: "select", required: true, value: r.currency ?? rfq.currency, options: [["ZAR", "ZAR"], ["USD", "USD"]] },
                  ...rfq.items.flatMap((i) => {
                    const old = r.lines.find((l) => l.rfq_item_id === i.id);
                    return [
                      { name: `cost-${i.id}`, label: `Unit cost: ${i.description}`, type: "number" as const, min: "0", value: old?.unit_cost },
                      { name: `days-${i.id}`, label: `Lead time in days: ${i.description}`, type: "number" as const, min: "0", step: "1", value: old?.lead_time_days?.toString() },
                    ];
                  }),
                  { name: "freight_cost", label: "Freight cost", type: "number", min: "0", value: r.freight_cost ?? "0" },
                  { name: "notes", label: "Notes", type: "textarea", value: r.notes },
                ]}
                onSubmit={async (v) => {
                  await call("PUT", `/ops/supplier-requests/${r.id}/offer`, {
                    currency: v.currency, freight_cost: v.freight_cost || "0", notes: v.notes,
                    lines: rfq.items.filter((i) => v[`cost-${i.id}`]).map((i) => ({ rfq_item_id: i.id, unit_cost: v[`cost-${i.id}`], lead_time_days: v[`days-${i.id}`] ? Number(v[`days-${i.id}`]) : null })),
                  });
                  await reload();
                }} />
              {r.status === "requested" && <p style={{ marginTop: "1rem" }}><ActionButton quiet action={async () => { await post(`/ops/supplier-requests/${r.id}/decline`); await reload(); }}>Supplier declined</ActionButton></p>}
            </Reveal>
          )}
        </div>
      ))}
      {can("supplier.manage") && ["new", "sourcing"].includes(rfq.status) && (
        <Reveal title="Request a price">
          <ActionForm submit="Send price request" done="Sent"
            fields={[{ name: "supplier_id", label: "Supplier", type: "select", required: true, options: free.map((s) => [s.id, s.name]), hint: "The supplier does not see the customer's name." },
              { name: "deadline", label: "Answer needed by", type: "date", required: true, value: isoDay(3), min: isoDay(0) }]}
            onSubmit={async (v) => { await post(`/ops/rfqs/${rfq.id}/supplier-requests`, v); await reload(); }} />
        </Reveal>
      )}
    </Section>
  );
}

export default function RfqDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = useSession();
  const state = useApi<StaffRfq>(`/ops/rfqs/${id}`);
  const requests = useApi<SupplierRequest[]>(can("cost.view") ? `/ops/rfqs/${id}/supplier-requests` : null);
  const versions = useApi<QuoteVersion[]>(can("quote.view") ? `/ops/rfqs/${id}/quote-versions` : null);
  const stock = useApi<StockItem[]>(can("inventory.view") ? "/ops/inventory" : null);
  const people = useApi<StaffDirectory>("/ops/staff");
  const linked = Boolean(state.data?.org_id) && ["new", "info_needed", "sourcing", "quoted"].includes(state.data?.status ?? "");
  const ready = useApi<QuoteDraft>(can("quote.manage") && linked ? `/ops/rfqs/${id}/quote-draft` : null);
  return (
    <Loaded state={state}>{(r) => {
      const open = ["new", "info_needed", "sourcing", "quoted"].includes(r.status);
      const drafting = versions.data?.some((v) => ["draft", "pending_approval"].includes(v.status));
      return (
        <>
          <PageHead title={`${r.ref}: ${r.company_name}`} back={["/ops/rfqs", "All requests"]}><Status value={r.status} /></PageHead>
          {!r.org_id && open && can("customer.manage") && <Customer rfq={r} onChange={state.setData} />}
          <Facts items={[["Next action", r.next_action], ["Due", <span key="d" className={r.overdue ? "overdue" : ""}>{dateTime(r.due_at)}</span>], ["Owner", r.owner ?? "Nobody"], ["Priority", label(r.priority)],
            ["Contact", [r.contact_name, r.contact_email, r.contact_phone].filter(Boolean).join(", ")], ["Destination", [r.destination_city, r.destination_country].filter(Boolean).join(", ") || "Not given"], ["Needed by", date(r.required_date)], ["Currency", r.currency]]} />
          <Section title="Items">
            <Table caption="Requested items" head={["Item", "Quantity", "Specifications"]} empty="" rows={r.items.map((i) => [i.description, `${quantity(i.quantity)} ${i.unit}`, i.specifications || "None given"])} />
            {r.details && <p className="pre" style={{ marginTop: "1rem" }}>{r.details}</p>}
            {r.delivery_address && <p className="pre">Deliver to: {r.delivery_address}</p>}
          </Section>
          {can("cost.view") && <Loaded state={requests}>{(list) => <Sourcing rfq={r} requests={list} reload={async () => { await requests.reload(); await ready.reload(); await state.reload(); }} />}</Loaded>}
          {can("quote.view") && (
            <Section title="Quotes">
              <Loaded state={versions}>{(list) => (
                <Table caption="Quote versions" head={["Quote", "Status", "Total", "Margin", "Valid until"]} empty="No quote yet."
                  rows={list.map((v) => [<Link key="l" href={`/ops/quotes/${v.id}`}>{v.ref} version {v.version}</Link>, <Status key="s" value={v.status} />, money(v.total, v.currency), `${v.margin_pct}%`, date(v.valid_until)])} />
              )}</Loaded>
              {can("quote.manage") && open && r.org_id && versions.data && !drafting && requests.data && stock.data && ready.data && (
                <Reveal title="Prepare a quote" open={r.status !== "quoted"}>
                  <QuoteEditor key={JSON.stringify(ready.data)} rfq={r} start={ready.data} offers={requests.data} stock={stock.data} onSaved={(v) => router.push(`/ops/quotes/${v.id}`)} />
                </Reveal>
              )}
            </Section>
          )}
          <Section title="Messages and notes">
            <Thread messages={r.messages} me="staff" />
            {can("rfq.manage") && open && r.org_id && <Reveal title="Ask the customer a question"><ActionForm submit="Send question" done="Sent" fields={[{ name: "body", label: "Question", type: "textarea", required: true }]} onSubmit={async (v) => state.setData(await post<StaffRfq>(`/ops/rfqs/${id}/request-info`, v))} /></Reveal>}
            <Reveal title="Add an internal note"><ActionForm submit="Add note" done="Added" fields={[{ name: "body", label: "Note", type: "textarea", required: true }]} onSubmit={async (v) => state.setData(await post<StaffRfq>(`/ops/rfqs/${id}/notes`, v))} /></Reveal>
          </Section>
          <Section title="Files"><Documents items={r.documents} base="ops" /></Section>
          {can("rfq.manage") && open && (
            <Section title="Manage">
              <Reveal title="Correct the contact details">
                <ActionForm submit="Save contact" fields={[
                  { name: "contact_name", label: "Name", required: true, value: r.contact_name },
                  { name: "contact_email", label: "Email", type: "email", value: r.contact_email },
                  { name: "contact_phone", label: "Phone", type: "tel", value: r.contact_phone ?? "", hint: "With country code, for example +27 82 123 4567." },
                  { name: "whatsapp_ok", label: "They agreed to WhatsApp messages on this number", type: "checkbox" }]}
                  onSubmit={async (v) => state.setData(await call<StaffRfq>("PUT", `/ops/rfqs/${id}/contact`, { ...v, contact_phone: v.contact_phone || null, whatsapp_ok: v.whatsapp_ok === "yes" }))} />
              </Reveal>
              <Reveal title="Change owner or priority">
                <ActionForm submit="Save" fields={[
                  { name: "owner_id", label: "Owner", type: "select", value: r.owner_id ?? "", options: [["", "Keep as is"], ...(people.data?.members ?? []).filter((m) => m.is_active).map((m): [string, string] => [m.user_id, `${m.name}, ${label(m.role)}`])] },
                  { name: "priority", label: "Priority", type: "select", required: true, value: r.priority, options: PRIORITIES }]}
                  onSubmit={async (v) => state.setData(await call<StaffRfq>("PATCH", `/ops/rfqs/${id}`, { owner_id: v.owner_id || null, priority: v.priority }))} />
              </Reveal>
              <Reveal title="Cancel this request"><ActionForm danger submit="Cancel request" fields={[{ name: "reason", label: "Reason", type: "textarea", required: true }]} onSubmit={async (v) => state.setData(await post<StaffRfq>(`/ops/rfqs/${id}/cancel`, v))} /></Reveal>
            </Section>
          )}
        </>
      );
    }}</Loaded>
  );
}
