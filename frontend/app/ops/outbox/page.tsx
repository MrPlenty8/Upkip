"use client";

import { ActionButton, Loaded, PageHead, Section, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime } from "@/lib/format";

type Ready = { id: string; channel: string; to: string; name: string; subject: string; body: string; url: string; created_at: string };

export default function Outbox() {
  const state = useApi<Ready[]>("/ops/outbox");
  const act = (id: string, what: "sent" | "skip") => async () => { await post(`/ops/outbox/${id}/${what}`); await state.reload(); };
  return (
    <>
      <PageHead title="Ready messages" />
      <p>These are written and waiting. Open one, press send in WhatsApp or your email, then mark it as sent here.</p>
      <Loaded state={state}>{(rows) => rows.length ? rows.map((m) => (
        <Section key={m.id} title={`${m.subject}: ${m.name || m.to}`} aside={<time dateTime={m.created_at}>{dateTime(m.created_at)}</time>}>
          <p className="muted">{m.channel === "whatsapp" ? "WhatsApp" : "Email"} to {m.to}</p>
          <p className="pre notice">{m.body}</p>
          <div className="actions">
            <a className="button" href={m.url} target="_blank" rel="noreferrer">{m.channel === "whatsapp" ? "Open in WhatsApp" : "Open in email"}</a>
            <ActionButton quiet action={act(m.id, "sent")}>I sent it</ActionButton>
            <ActionButton quiet action={act(m.id, "skip")}>Do not send</ActionButton>
          </div>
        </Section>
      )) : <p className="empty">No messages are waiting.</p>}</Loaded>
    </>
  );
}
