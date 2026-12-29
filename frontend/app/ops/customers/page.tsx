"use client";

import Link from "next/link";
import { useSession } from "@/components/session";
import { ActionForm, Loaded, PageHead, Reveal, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import type { Org } from "@/lib/types";

export default function Customers() {
  const { can } = useSession();
  const state = useApi<Org[]>("/ops/customers");
  return (
    <>
      <PageHead title="Customers" />
      <Loaded state={state}>{(rows) => (
        <Table caption="Customers" head={["Company", "Country", "Currency", "Status"]} empty="Customers appear here when you add them or link a request."
          rows={rows.map((o) => [<Link key="l" href={`/ops/customers/${o.id}`}>{o.name}</Link>, o.country || "Not set", o.currency, <Status key="s" value={o.is_active ? "active" : "cancelled"} text={o.is_active ? "Active" : "Inactive"} />])} />
      )}</Loaded>
      {can("customer.manage") && <Reveal title="Add a customer"><ActionForm submit="Add customer" done="Added" fields={[{ name: "name", label: "Company", required: true }, { name: "country", label: "Country" }, { name: "currency", label: "Currency", type: "select", required: true, value: "ZAR", options: [["ZAR", "ZAR"], ["USD", "USD"]] }]} onSubmit={async (v) => { await post("/ops/customers", v); await state.reload(); }} /></Reveal>}
    </>
  );
}
