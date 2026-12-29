"use client";

import Link from "next/link";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { date, money } from "@/lib/format";
import type { CustomerQuote } from "@/lib/types";

export default function Quotes() {
  const state = useApi<CustomerQuote[]>("/portal/quotes");
  return (
    <>
      <PageHead title="Quotes" />
      <Loaded state={state}>{(rows) => (
        <Table caption="Your quotes" head={["Quote", "Status", "Total", "Valid until", "For request"]} empty="Quotes appear here when we have priced a request."
          rows={rows.map((q) => [<Link key="l" href={`/portal/quotes/${q.id}`}>{q.ref} version {q.version}</Link>, <Status key="s" value={q.status} text={q.status_label} />,
            money(q.total, q.currency), date(q.valid_until), q.rfq_ref])} />
      )}</Loaded>
    </>
  );
}
