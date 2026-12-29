"use client";

import Link from "next/link";
import { useState } from "react";
import { Filter } from "@/components/filter";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { date, money } from "@/lib/format";
import type { QuoteVersion } from "@/lib/types";

export default function Quotes() {
  const [show, setShow] = useState("all");
  const state = useApi<QuoteVersion[]>(`/ops/quotes${show === "all" ? "" : `?status=${show}`}`);
  return (
    <>
      <PageHead title="Quotes"><Filter value={show} onChange={setShow} options={["all", "draft", "pending_approval", "sent", "revision_requested", "accepted", "declined", "expired"]} /></PageHead>
      <Loaded state={state}>{(rows) => (
        <Table caption="Quotes" head={["Quote", "Customer", "Status", "Total", "Margin", "Valid until", "Approval"]} empty="No quotes here."
          rows={rows.map((v) => [<Link key="l" href={`/ops/quotes/${v.id}`}>{v.ref} version {v.version}</Link>, v.customer, <Status key="s" value={v.status} />, money(v.total, v.currency), `${v.margin_pct}%`, date(v.valid_until), v.status === "pending_approval" ? (v.needs_exception_approval ? "Finance" : "Operations or finance") : "Not needed now"])} />
      )}</Loaded>
    </>
  );
}
