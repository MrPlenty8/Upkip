"use client";

import { useSession } from "@/components/session";
import { ActionButton, ActionForm, Loaded, PageHead, Reveal, Section, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { dateTime, label } from "@/lib/format";

type Failure = { id: string; kind: string; owner_role: string; attempts: number; error: string; failed_at: string; about: Record<string, unknown> };
type Differences = Record<string, Record<string, unknown>[]>;

const show = (v: unknown) => (typeof v === "object" ? JSON.stringify(v) : String(v));

export default function Failures() {
  const { can } = useSession();
  const state = useApi<Failure[]>("/ops/failures");
  const checks = useApi<Differences>("/ops/reconciliation");
  return (
    <>
      <PageHead title="Failures" />
      <Section title="Failed automations">
        <Loaded state={state}>{(rows) => rows.length ? rows.map((f) => (
          <div key={f.id} style={{ marginBottom: "1.5rem" }}>
            <h3>{label(f.kind)}</h3>
            <p>{f.error}</p>
            <p className="muted">Failed {dateTime(f.failed_at)} after {f.attempts} attempt{f.attempts === 1 ? "" : "s"}. Owner: {label(f.owner_role)}.</p>
            <ul className="files">{Object.entries(f.about).map(([k, v]) => <li key={k}>{label(k)}: {show(v)}</li>)}</ul>
            {can("failure.manage") && (
              <>
                <p style={{ marginTop: "0.75rem" }}><ActionButton action={async () => { await post(`/ops/failures/${f.id}/retry`); await state.reload(); }}>Try again</ActionButton></p>
                <Reveal title="Dismiss"><ActionForm submit="Dismiss failure" danger fields={[{ name: "note", label: "How was this handled?", required: true }]} onSubmit={async (v) => { await post(`/ops/failures/${f.id}/dismiss`, v); await state.reload(); }} /></Reveal>
              </>
            )}
          </div>
        )) : <p className="empty">No failed automations.</p>}</Loaded>
      </Section>
      <Section title="Records that disagree">
        <Loaded state={checks}>{(d) => (
          <>{Object.entries(d).map(([name, rows]) => (
            <div key={name} style={{ marginBottom: "1rem" }}>
              <h3>{label(name)}</h3>
              <Table caption={label(name)} head={Object.keys(rows[0] ?? {}).map(label)} empty="No differences." rows={rows.map((r) => Object.values(r).map(show))} />
            </div>
          ))}</>
        )}</Loaded>
      </Section>
    </>
  );
}
