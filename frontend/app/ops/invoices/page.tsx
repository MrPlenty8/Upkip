"use client";

import Link from "next/link";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { date, money } from "@/lib/format";
import type { Invoice } from "@/lib/types";

export default function Invoices() {
  const state = useApi<Invoice[]>("/ops/invoices");
  return (
    <>
      <PageHead title="Invoices" />
      <p className="notice warn">These are pro forma invoices. Tax invoices stay off until tax and accounting rules are confirmed.</p>
      <Loaded state={state}>{(rows) => (
        <Table caption="Invoices" head={["Invoice", "Customer", "Order", "Status", "Total", "Due"]} empty="Create an invoice from an order."
          rows={rows.map((i) => [<Link key="l" href={`/ops/invoices/${i.id}`}>{i.ref}</Link>, i.customer, i.order.ref, <Status key="s" value={i.status} />, money(i.total, i.currency), date(i.due_date)])} />
      )}</Loaded>
    </>
  );
}
