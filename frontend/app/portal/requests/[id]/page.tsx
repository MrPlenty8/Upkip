"use client";

import { useParams } from "next/navigation";
import { ActionForm, Documents, Facts, Loaded, PageHead, Reveal, Section, Status, Table, Thread, useApi } from "@/components/ui";
import { post, upload } from "@/lib/api";
import { date, quantity } from "@/lib/format";
import type { Doc, Message, RfqItem } from "@/lib/types";

type Rfq = {
  ref: string; status: string; status_label: string; created_at: string; required_date: string | null; destination: string;
  delivery_address: string; currency: string; details: string; items: RfqItem[]; messages: Message[]; documents: Doc[];
};

export default function RequestDetail() {
  const { id } = useParams<{ id: string }>();
  const state = useApi<Rfq>(`/portal/rfqs/${id}`);
  return (
    <Loaded state={state}>{(r) => {
      const open = ["new", "info_needed", "sourcing", "quoted"].includes(r.status);
      return (
        <>
          <PageHead title={`Request ${r.ref}`} back={["/portal/requests", "All requests"]}><Status value={r.status} text={r.status_label} /></PageHead>
          {r.status === "info_needed" && <p className="notice warn">We need an answer from you before we can quote. See our question below.</p>}
          <Facts items={[["Sent", date(r.created_at)], ["Needed by", date(r.required_date)], ["Destination", r.destination], ["Currency", r.currency]]} />
          <Section title="Items">
            <Table caption="Requested items" head={["Item", "Quantity", "Specifications"]} empty=""
              rows={r.items.map((i) => [i.description, `${quantity(i.quantity)} ${i.unit}`, i.specifications || "None given"])} />
            {r.details && <p className="pre" style={{ marginTop: "1rem" }}>{r.details}</p>}
          </Section>
          <Section title="Messages">
            <Thread messages={r.messages} me="customer" />
            {open && <ActionForm submit="Send message" done="Sent" fields={[{ name: "body", label: "Your message", type: "textarea", required: true }]}
              onSubmit={async (v) => state.setData(await post<Rfq>(`/portal/rfqs/${id}/messages`, v))} />}
          </Section>
          <Section title="Files">
            <Documents items={r.documents} base="portal" />
            {open && <Reveal title="Add files"><ActionForm submit="Upload" done="Uploaded" fields={[{ name: "files", label: "Files", type: "files", required: true }]}
              onSubmit={async (_, files) => state.setData(await upload<Rfq>(`/portal/rfqs/${id}/files`, undefined, files))} /></Reveal>}
          </Section>
        </>
      );
    }}</Loaded>
  );
}
