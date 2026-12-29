"use client";

import Link from "next/link";
import { useState } from "react";
import { Filter } from "@/components/filter";
import { Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { dateTime, label } from "@/lib/format";
import type { StaffRfq } from "@/lib/types";

export default function Rfqs() {
  const [show, setShow] = useState("open");
  const query = show === "open" ? "" : show === "mine" ? "?mine=true" : `?status=${show}`;
  const state = useApi<StaffRfq[]>(`/ops/rfqs${query}`);
  return (
    <>
      <PageHead title="Requests"><Filter value={show} onChange={setShow} options={["open", ["mine", "Mine"], "new", "info_needed", "sourcing", "quoted", "won", "lost", "cancelled"]} /></PageHead>
      <Loaded state={state}>{(rows) => (
        <Table caption="Request queue" head={["Request", "Company", "Status", "Items", "Owner", "Priority", "Due", "Next action"]} empty="No requests here."
          rows={rows.map((r) => [<Link key="l" href={`/ops/rfqs/${r.id}`}>{r.ref}</Link>, r.customer ?? `${r.company_name} (unconfirmed)`, <Status key="s" value={r.status} />,
            r.item_count > 1 ? `${r.summary} and ${r.item_count - 1} more` : r.summary, r.owner ?? "Nobody", label(r.priority), <span key="d" className={r.overdue ? "overdue" : ""}>{dateTime(r.due_at)}{r.overdue && " (overdue)"}</span>, r.next_action])} />
      )}</Loaded>
    </>
  );
}
