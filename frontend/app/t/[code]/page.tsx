"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { PublicPage } from "@/components/public";
import { ShipmentList } from "@/components/shipments";
import { ActionForm, Loaded, PageHead, RouteLine, Section, Status, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { date, quantity } from "@/lib/format";
import type { TrackedShipment } from "@/lib/types";

type Tracked = {
  ref: string; tracking_code: string; status_label: string; milestones: string[]; milestone: number | null; promised_date: string | null;
  lines: { description: string; quantity: string; unit: string }[]; shipments: TrackedShipment[];
};

export default function TrackedOrder() {
  const code = decodeURIComponent(useParams<{ code: string }>().code);
  const path = `/public/track/${encodeURIComponent(code)}`;
  const state = useApi<Tracked>(path);
  if (state.error?.status === 404)
    return (
      <PublicPage>
        <PageHead title="We do not know that number" />
        <div className="card"><p>Check the tracking number in our message. It starts with TRK. A number that starts with UPK or REQ is your request, before it became an order.</p><Link className="button" href="/track">Try again</Link></div>
      </PublicPage>
    );
  return (
    <PublicPage>
      <Loaded state={state}>{(o) => (
        <>
          <PageHead title={o.status_label}><p>Order {o.ref}, tracking number {o.tracking_code}{o.promised_date && `. Expected ${date(o.promised_date)}`}</p></PageHead>
          {o.milestone !== null ? <Section title="Progress"><RouteLine stops={o.milestones} current={o.milestone} /></Section> : <p className="card"><Status value={o.status_label.toLowerCase()} text={o.status_label} /></p>}
          <Section title="Shipments"><ShipmentList shipments={o.shipments} /></Section>
          <Section title="Items"><ul className="files">{o.lines.map((l, i) => <li key={i}>{quantity(l.quantity)} {l.unit}: {l.description}</li>)}</ul></Section>
          <Section title="Write to us about this order">
            <ActionForm submit="Send message" done="Sent. We will answer you directly."
              fields={[{ name: "name", label: "Your name", required: true, autoComplete: "name" }, { name: "body", label: "Message", type: "textarea", required: true }]}
              onSubmit={(v) => post(`${path}/messages`, v)} />
          </Section>
        </>
      )}</Loaded>
    </PublicPage>
  );
}
