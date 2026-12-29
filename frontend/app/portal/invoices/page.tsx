"use client";

import Link from "next/link";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { date, money } from "@/lib/format";
import type { Invoice } from "@/lib/types";

export default function Invoices() {
  const state = useApi<Invoice[]>("/portal/invoices");
  return (
    <>
      <PageHead title="Invoices" />
      <Loaded state={state}>{(rows) => (
        <Table caption="Your invoices" head={["Invoice", "Status", "Order", "Total", "Due"]} empty="Invoices appear here after you approve a quote."
          rows={rows.map((i) => [<Link key="l" href={`/portal/invoices/${i.id}`}>{i.ref}</Link>, <Status key="s" value={i.status} text={i.status === "issued" ? "To pay" : "Paid"} />, i.order.ref, money(i.total, i.currency), date(i.due_date)])} />
      )}</Loaded>
    </>
  );
}
