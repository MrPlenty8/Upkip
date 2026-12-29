"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ActionForm, type FieldDef, Loaded, PageHead, Section, Status, Table, useApi } from "@/components/ui";
import { upload } from "@/lib/api";
import { dateTime, label } from "@/lib/format";

type Row = { id: string; ref: string; subject: string; status: string; status_label: string; updated_at: string; order: { ref: string } | null };
type OrderParts = { ref: string; lines: { id: string; description: string }[]; shipments: { id: string; ref: string; packages: { id: string; ref: string }[] }[] };
const CATEGORIES = ["order_status", "delivery", "damaged_or_wrong_item", "return", "invoice", "quote", "other"];

function Tickets() {
  const router = useRouter();
  const about = useSearchParams().get("order");
  const tickets = useApi<Row[]>("/portal/tickets");
  const orders = useApi<{ id: string; ref: string }[]>("/portal/orders");
  const order = useApi<OrderParts>(about ? `/portal/orders/${about}` : null);
  const o = order.data;
  const parts: [string, string][] = o ? [
    ["", "The whole order"],
    ...o.shipments.map((s): [string, string] => [`shipment_id:${s.id}`, `Shipment ${s.ref}`]),
    ...o.shipments.flatMap((s) => s.packages).map((p): [string, string] => [`package_id:${p.id}`, `Package ${p.ref}`]),
    ...o.lines.map((l): [string, string] => [`order_line_id:${l.id}`, l.description]),
  ] : [];
  const which: FieldDef = about
    ? { name: "part", label: `Which part of order ${o?.ref ?? ""}?`, type: "select", value: "", options: parts }
    : { name: "order_id", label: "Order", type: "select", value: "", options: [["", "Not about an order"], ...(orders.data ?? []).map((x): [string, string] => [x.id, x.ref])] };
  return (
    <>
      <PageHead title="Support" />
      <Loaded state={tickets}>{(rows) => (
        <Section title="Your tickets">
          <Table caption="Your tickets" head={["Ticket", "Subject", "Status", "Order", "Updated"]} empty="You have no tickets."
            rows={rows.map((t) => [<Link key="l" href={`/portal/tickets/${t.id}`}>{t.ref}</Link>, t.subject, <Status key="s" value={t.status} text={t.status_label} />, t.order?.ref ?? "None", dateTime(t.updated_at)])} />
        </Section>
      )}</Loaded>
      <Section title="Open a ticket">
        {(orders.error || order.error) && <p className="notice bad" role="alert">{(order.error ?? orders.error)?.message}</p>}
        {(!about || o) && (
          <ActionForm submit="Open ticket"
            fields={[
              which,
              { name: "category", label: "Topic", type: "select", required: true, options: CATEGORIES.map((c) => [c, label(c)]) },
              { name: "subject", label: "Subject", required: true },
              { name: "body", label: "What happened?", type: "textarea", required: true },
              { name: "files", label: "Photos or files", type: "files" },
            ]}
            onSubmit={async ({ part, ...v }, files) => {
              const [field, partId] = (part ?? "").split(":");
              const t = await upload<Row>("/portal/tickets", { ...v, order_id: about ?? (v.order_id || null), ...(partId && { [field]: partId }) }, files);
              router.push(`/portal/tickets/${t.id}`);
            }} />
        )}
      </Section>
    </>
  );
}

export default function Page() {
  return <Suspense><Tickets /></Suspense>;
}
