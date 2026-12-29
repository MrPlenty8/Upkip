"use client";

import Link from "next/link";
import { Loaded, PageHead, Section, Status, Table, useApi } from "@/components/ui";
import { useSession } from "@/components/session";
import { date, dateTime, money } from "@/lib/format";
import type { CustomerQuote } from "@/lib/types";

type OrderRow = { id: string; ref: string; status_label: string; promised_date: string | null; summary: string };

export default function Overview() {
  const { me } = useSession();
  const quotes = useApi<CustomerQuote[]>("/portal/quotes");
  const orders = useApi<OrderRow[]>("/portal/orders");
  const notices = useApi<{ id: string; title: string; created_at: string }[]>("/portal/notices");
  return (
    <>
      <PageHead title={me.organization.name}><Link className="button" href="/portal/requests/new">Request a quote</Link></PageHead>
      <Loaded state={quotes}>{(rows) => {
        const waiting = rows.filter((q) => q.status === "sent");
        return waiting.length ? (
          <Section title="Quotes waiting for you">
            <Table caption="Quotes waiting for approval" head={["Quote", "Total", "Valid until"]} empty=""
              rows={waiting.map((q) => [<Link key="l" href={`/portal/quotes/${q.id}`}>{q.ref}</Link>, money(q.total, q.currency), date(q.valid_until)])} />
          </Section>
        ) : null;
      }}</Loaded>
      <Section title="Orders in progress">
        <Loaded state={orders}>{(rows) => (
          <Table caption="Orders in progress" head={["Order", "Status", "Items", "Expected"]} empty="No orders in progress. Approved quotes appear here."
            rows={rows.filter((o) => !["Closed", "Cancelled"].includes(o.status_label)).map((o) => [
              <Link key="l" href={`/portal/orders/${o.id}`}>{o.ref}</Link>, <Status key="s" value={o.status_label.toLowerCase()} text={o.status_label} />, o.summary, date(o.promised_date)])} />
        )}</Loaded>
      </Section>
      <Section title="Recent updates">
        <Loaded state={notices}>{(rows) => rows.length ? (
          <ul className="files">{rows.map((n) => <li key={n.id}>{n.title} <time dateTime={n.created_at}>{dateTime(n.created_at)}</time></li>)}</ul>
        ) : <p className="empty">Updates on requests, orders and tickets appear here.</p>}</Loaded>
      </Section>
    </>
  );
}
