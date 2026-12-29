"use client";

import Link from "next/link";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { date } from "@/lib/format";

type Row = { id: string; ref: string; status: string; status_label: string; created_at: string; summary: string; item_count: number; destination: string };

export default function Requests() {
  const state = useApi<Row[]>("/portal/rfqs");
  return (
    <>
      <PageHead title="Requests"><Link className="button" href="/portal/requests/new">Request a quote</Link></PageHead>
      <Loaded state={state}>{(rows) => (
        <Table caption="Your requests" head={["Request", "Status", "Items", "Destination", "Sent"]} empty="You have not sent a request yet."
          rows={rows.map((r) => [<Link key="l" href={`/portal/requests/${r.id}`}>{r.ref}</Link>, <Status key="s" value={r.status} text={r.status_label} />,
            r.item_count > 1 ? `${r.summary} and ${r.item_count - 1} more` : r.summary, r.destination, date(r.created_at)])} />
      )}</Loaded>
    </>
  );
}
