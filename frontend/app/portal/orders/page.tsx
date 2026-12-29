"use client";

import Link from "next/link";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { date, money } from "@/lib/format";

type Row = { id: string; ref: string; status_label: string; promised_date: string | null; currency: string; total: string; po_number: string; summary: string };

export default function Orders() {
  const state = useApi<Row[]>("/portal/orders");
  return (
    <>
      <PageHead title="Orders" />
      <Loaded state={state}>{(rows) => (
        <Table caption="Your orders" head={["Order", "Status", "Items", "Expected", "Total", "Your PO"]} empty="Approved quotes become orders and appear here."
          rows={rows.map((o) => [<Link key="l" href={`/portal/orders/${o.id}`}>{o.ref}</Link>, <Status key="s" value={o.status_label.toLowerCase()} text={o.status_label} />,
            o.summary, date(o.promised_date), money(o.total, o.currency), o.po_number || "None"])} />
      )}</Loaded>
    </>
  );
}
