"use client";

import Link from "next/link";
import { Pipeline } from "@/components/pipeline";
import { useSession } from "@/components/session";
import { ActionButton, Loaded, PageHead, Reveal, Status, Table, useApi } from "@/components/ui";
import { WorkQueue } from "@/components/work-queue";
import { post } from "@/lib/api";
import { dateTime, label } from "@/lib/format";

type Alert = { id: string; title: string; severity: string; entity_type: string; entity_id: string; owner_role: string; created_at: string };

const PLACE: Record<string, string> = {
  rfqs: "/ops/rfqs/", quote_versions: "/ops/quotes/", orders: "/ops/orders/", tickets: "/ops/tickets/", invoices: "/ops/invoices/",
};
const LIST: Record<string, string> = {
  tasks: "/ops/tasks", exception_cases: "/ops/exceptions", returns: "/ops/returns", inbound_messages: "/ops/inbox", jobs: "/ops/failures",
};

function where(a: Alert) {
  return PLACE[a.entity_type] ? PLACE[a.entity_type] + a.entity_id : LIST[a.entity_type];
}

export default function Today() {
  const { me, can } = useSession();
  const alerts = useApi<Alert[]>("/ops/alerts");
  return (
    <>
      <PageHead title="Today"><span className="muted">{me.name}, {label(me.role)}</span></PageHead>
      <WorkQueue />
      {can("rfq.view") && <Pipeline />}
      <Reveal title="Alerts and notifications">
        <Loaded state={alerts}>{(rows) => (
          <Table caption="Alerts" head={["What", "Importance", "For", "Since", "Clear"]} empty="Nothing needs attention."
            rows={rows.map((a) => {
              const href = where(a);
              return [href ? <Link key="l" href={href}>{a.title}</Link> : a.title, <Status key="s" value={a.severity === "normal" ? "info" : a.severity} text={label(a.severity)} />, label(a.owner_role), dateTime(a.created_at),
                <ActionButton key="b" quiet action={async () => { await post(`/ops/alerts/${a.id}/acknowledge`); await alerts.reload(); }}>Mark handled</ActionButton>];
            })} />
        )}</Loaded>
      </Reveal>
    </>
  );
}
