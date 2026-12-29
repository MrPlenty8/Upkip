"use client";

import Link from "next/link";
import { Pipeline } from "@/components/pipeline";
import { useSession } from "@/components/session";
import { ActionButton, Loaded, PageHead, Section, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime, label } from "@/lib/format";

type Alert = { id: string; title: string; severity: string; entity_type: string; entity_id: string; owner_role: string; created_at: string };

const COUNTS: [string, string, string][] = [
  ["requests", "Requests to work on", "/ops/rfqs"], ["quotes_to_approve", "Quotes to approve", "/ops/quotes"], ["orders", "Open orders", "/ops/orders"],
  ["tasks", "Warehouse and buying tasks", "/ops/tasks"], ["tasks_overdue", "Overdue tasks", "/ops/tasks"], ["tickets", "Tickets to answer", "/ops/tickets"],
  ["exceptions", "Open exceptions", "/ops/exceptions"], ["inbox", "Unassigned messages", "/ops/inbox"], ["failures", "Failed automations", "/ops/failures"],
];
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
  const counts = useApi<Record<string, number>>("/ops/dashboard");
  const alerts = useApi<Alert[]>("/ops/alerts");
  return (
    <>
      <PageHead title="Today"><span className="muted">{me.name}, {label(me.role)}</span></PageHead>
      <Loaded state={counts}>{(c) => (
        <ul className="summary-grid">
          {COUNTS.filter(([k]) => k in c).map(([k, text, href]) => <li key={k}><Link href={href}><strong>{c[k]}</strong>{text}</Link></li>)}
        </ul>
      )}</Loaded>
      {can("rfq.view") && <Pipeline />}
      <Section title="Needs attention">
        <Loaded state={alerts}>{(rows) => (
          <Table caption="Alerts" head={["What", "Importance", "For", "Since", "Clear"]} empty="Nothing needs attention."
            rows={rows.map((a) => {
              const href = where(a);
              return [href ? <Link key="l" href={href}>{a.title}</Link> : a.title, <Status key="s" value={a.severity === "normal" ? "info" : a.severity} text={label(a.severity)} />, label(a.owner_role), dateTime(a.created_at),
                <ActionButton key="b" quiet action={async () => { await post(`/ops/alerts/${a.id}/acknowledge`); await alerts.reload(); }}>Mark handled</ActionButton>];
            })} />
        )}</Loaded>
      </Section>
    </>
  );
}
