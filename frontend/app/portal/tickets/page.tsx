"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ActionForm, Loaded, PageHead, Section, Status, Table, useApi } from "@/components/ui";
import { upload } from "@/lib/api";
import { dateTime, label } from "@/lib/format";

type Row = { id: string; ref: string; subject: string; status: string; status_label: string; updated_at: string; order: { ref: string } | null };
const CATEGORIES = ["order_status", "delivery", "damaged_or_wrong_item", "return", "invoice", "quote", "other"];

function Tickets() {
  const router = useRouter();
  const about = useSearchParams().get("order");
  const tickets = useApi<Row[]>("/portal/tickets");
  const orders = useApi<{ id: string; ref: string }[]>("/portal/orders");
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
        <Loaded state={orders}>{(list) => (
          <ActionForm submit="Open ticket"
            fields={[
              { name: "order_id", label: "Order", type: "select", value: about ?? "", options: [["", "Not about an order"], ...list.map((o): [string, string] => [o.id, o.ref])] },
              { name: "category", label: "Topic", type: "select", required: true, options: CATEGORIES.map((c) => [c, label(c)]) },
              { name: "subject", label: "Subject", required: true },
              { name: "body", label: "What happened?", type: "textarea", required: true },
              { name: "files", label: "Photos or files", type: "files" },
            ]}
            onSubmit={async (v, files) => {
              const t = await upload<Row>("/portal/tickets", { ...v, order_id: v.order_id || null }, files);
              router.push(`/portal/tickets/${t.id}`);
            }} />
        )}</Loaded>
      </Section>
    </>
  );
}

export default function Page() {
  return <Suspense><Tickets /></Suspense>;
}
