"use client";

import Link from "next/link";
import { useState } from "react";
import { Filter } from "@/components/filter";
import { useSession } from "@/components/session";
import { ActionButton, Loaded, PageHead, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { date, dateTime, label } from "@/lib/format";
import type { Task } from "@/lib/types";

export default function Tasks() {
  const { me } = useSession();
  const [show, setShow] = useState("all");
  const state = useApi<Task[]>(`/ops/tasks${show === "all" ? "" : show === "mine" ? "?mine=true" : `?kind=${show}`}`);
  return (
    <>
      <PageHead title="Tasks"><Filter value={show} onChange={setShow} options={["all", "mine", "procure", "receive", "pick", "pack", "quality", "dispatch", "inspect_return"]} /></PageHead>
      <p className="muted">Ordered by promised date, then priority.</p>
      <Loaded state={state}>{(rows) => (
        <Table caption="Task queue" head={["Task", "Order", "Customer", "Status", "Promised", "Priority", "Due", "Who", "Next action"]} empty="No open tasks."
          rows={rows.map((t) => [label(t.kind), <Link key="l" href={t.kind === "inspect_return" ? "/ops/returns" : `/ops/orders/${t.order.id}`}>{t.order.ref}</Link>, t.order.customer, <Status key="s" value={t.status} />, date(t.order.promised_date), label(t.order.priority), <span key="d" className={t.overdue ? "overdue" : ""}>{dateTime(t.due_at)}</span>,
            t.assignee ?? <ActionButton key="b" quiet action={async () => { await post(`/ops/tasks/${t.id}/assign`, { assignee_id: me.id }); await state.reload(); }}>Take task</ActionButton>, t.next_action])} />
      )}</Loaded>
    </>
  );
}
