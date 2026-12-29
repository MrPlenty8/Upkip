"use client";

import Link from "next/link";
import { useState } from "react";
import { Filter } from "@/components/filter";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { date, label } from "@/lib/format";
import type { StaffOrder } from "@/lib/types";

export default function Orders() {
  const [show, setShow] = useState("open");
  const state = useApi<StaffOrder[]>(`/ops/orders?status=${show}`);
  return (
    <>
      <PageHead title="Orders"><Filter value={show} onChange={setShow} options={["open", "delivered", "closed", "cancelled"]} /></PageHead>
      <Loaded state={state}>{(rows) => (
        <Table caption="Orders" head={["Order", "Customer", "Customer sees", "Items", "Promised", "Priority", "Filled from", "Owner"]} empty="No orders here."
          rows={rows.map((o) => [<Link key="l" href={`/ops/orders/${o.id}`}>{o.ref}</Link>, o.customer, <Status key="s" value={o.customer_status.toLowerCase()} text={o.customer_status} />, o.summary, date(o.promised_date), label(o.priority), o.fulfillment_mode === "owned" ? "Stock" : "Purchase", o.owner ?? "Nobody"])} />
      )}</Loaded>
    </>
  );
}
