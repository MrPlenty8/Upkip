"use client";

import { useParams } from "next/navigation";
import { useRef, useState } from "react";
import { PublicPage } from "@/components/public";
import { ActionButton, ActionForm, Loaded, PageHead, Reveal, Section, useApi } from "@/components/ui";
import { requestKey, upload } from "@/lib/api";
import { dateTime, label, quantity } from "@/lib/format";

type Delivery = {
  ref: string; order_ref: string; driver: string; status: string; delivered: boolean; received_by: string; address: string;
  contact_name: string; contact_phone: string | null; packages: { ref: string; weight_kg: string | null }[];
  lines: { description: string; quantity: string; unit: string }[]; events: { status: string; occurred_at: string; location: string }[];
};
const TEXT: Record<string, string> = { dispatched: "Ready to go", in_transit: "On the road", exception: "Problem reported" };
const name = (status: string) => TEXT[status] ?? label(status);

/** One delivery on the driver's phone. Each tap tells the office and the customer. */
export default function DriverDelivery() {
  const { token } = useParams<{ token: string }>();
  const state = useApi<Delivery>(`/public/driver/${token}`);
  const [place, setPlace] = useState("");
  // Kept per status until it succeeds, so tapping again after a lost connection counts once.
  const keys = useRef<Record<string, string>>({});
  const send = async (status: string, more: Record<string, string> = {}, files: File[] = []) => {
    const request_key = (keys.current[status] ??= requestKey());
    state.setData(await upload<Delivery>(`/public/driver/${token}/updates`, { status, request_key, location: place, ...more }, files));
    delete keys.current[status];
    setPlace("");
  };
  return (
    <PublicPage>
      <Loaded state={state}>{(d) => (
        <>
          <PageHead title={d.delivered ? "Delivered" : name(d.status)}><p>Delivery {d.ref}, order {d.order_ref}. Driver: {d.driver}</p></PageHead>
          {d.delivered ? <p className="card" role="status">Received by {d.received_by}. Thank you, this delivery is finished.</p> : (
            <>
              <Section title="Where to">
                <p className="pre"><strong>{d.address}</strong></p>
                <p>{d.contact_name}{d.contact_phone && <>, <a href={`tel:${d.contact_phone}`}>{d.contact_phone}</a></>}</p>
                <a className="button" target="_blank" rel="noreferrer" href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(d.address)}`}>Open in maps</a>
              </Section>
              <Section title="Tell the customer">
                <div className="field"><label htmlFor="place">Where are you now? <span className="muted">(optional)</span></label><input id="place" value={place} maxLength={150} onChange={(e) => setPlace(e.target.value)} /><p className="hint">The customer sees this.</p></div>
                <div className="driver-steps">
                  <ActionButton action={() => send("in_transit")}>I am on the road</ActionButton>
                  <ActionButton action={() => send("out_for_delivery")}>Almost there</ActionButton>
                </div>
              </Section>
              <Section title="Delivered">
                <ActionForm submit="Finish delivery" done="Delivered"
                  fields={[{ name: "received_by", label: "Who received it?", required: true }, { name: "files", label: "Photo of the goods or signed note", type: "files" }]}
                  onSubmit={(v, files) => send("delivered", v, files)} />
              </Section>
              <Section title="Something wrong?">
                <Reveal title="Report a problem">
                  <ActionForm submit="Report problem" danger done="Reported" fields={[{ name: "note", label: "What happened?", type: "textarea", required: true, hint: "Only the office sees this." }, { name: "files", label: "Photo", type: "files" }]}
                    onSubmit={(v, files) => send("exception", v, files)} />
                </Reveal>
              </Section>
            </>
          )}
          <Section title="What you are carrying">
            <ul className="files">{d.lines.map((l, i) => <li key={i}>{quantity(l.quantity)} {l.unit}: {l.description}</li>)}</ul>
            <p className="muted">{d.packages.map((p) => p.ref + (p.weight_kg ? `, ${quantity(p.weight_kg)} kg` : "")).join("; ")}</p>
          </Section>
          <Section title="Updates"><ul className="files">{d.events.map((e, i) => <li key={i}><time dateTime={e.occurred_at}>{dateTime(e.occurred_at)}</time> {name(e.status)}{e.location && `, ${e.location}`}</li>)}</ul></Section>
        </>
      )}</Loaded>
    </PublicPage>
  );
}
