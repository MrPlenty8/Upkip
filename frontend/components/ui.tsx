"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useCallback, useEffect, useId, useRef, useState } from "react";
import { ApiError, get, requestKey } from "@/lib/api";
import { fileSize, label as words } from "@/lib/format";
import type { Doc } from "@/lib/types";

// Data

export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ data?: T; error?: ApiError; path?: string | null }>({});
  const latest = useRef(0);
  const reload = useCallback(async () => {
    if (!path) return;
    const request = ++latest.current;
    try {
      const data = await get<T>(path);
      if (request === latest.current) setState({ data, path });
    } catch (error) {
      if (request === latest.current) setState({ error: error as ApiError, path });
    }
  }, [path]);
  useEffect(() => {
    void reload();
  }, [reload]);
  const current = state.path === path ? state : {};
  const setData = useCallback((data: T) => {
    latest.current++;
    setState({ data, path });
  }, [path]);
  return { data: current.data, error: current.error, reload, setData };
}

/** Shows loading and failure states, then the content. */
export function Loaded<T>({ state, children }: { state: { data?: T; error?: ApiError; reload: () => void }; children: (data: T) => ReactNode }) {
  if (state.error)
    return (
      <div className="notice bad" role="alert">
        <p>{state.error.message}</p>
        {state.error.status !== 404 && state.error.status !== 403 && <button className="quiet" onClick={state.reload}>Try again</button>}
      </div>
    );
  if (state.data === undefined) return <p className="muted" role="status">Loading…</p>;
  return <>{children(state.data)}</>;
}

// Text and status

const TONE: Record<string, string> = {
  good: "following accepted won passed paid delivered done resolved approved closed shipped received on_track met active packed_ok",
  warn: "info_needed pending_approval revision_requested blocked at_risk waiting_customer requested high draft issued open_exception expired",
  bad: "declined lost failed breached missed urgent critical exception overdue cancelled mismatch rejected",
};

export function Status({ value, text }: { value: string; text?: string }) {
  const tone = Object.keys(TONE).find((t) => TONE[t].split(" ").includes(value)) ?? "info";
  return <span className={`status ${tone}`}>{text ?? words(value)}</span>;
}

export function PageHead({ title, back, children }: { title: ReactNode; back?: [string, string]; children?: ReactNode }) {
  return (
    <header className="page-head">
      {back && <Link className="back" href={back[0]}>{back[1]}</Link>}
      <div className="page-title">
        <h1>{title}</h1>
        {children}
      </div>
    </header>
  );
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="facts">
      {items.map(([k, v]) => (
        <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
      ))}
    </dl>
  );
}

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  const id = useId();
  return (
    <section className="section" aria-labelledby={id}>
      <div className="section-head"><h2 id={id}>{title}</h2>{aside}</div>
      {children}
    </section>
  );
}

export function Table({ caption, head, rows, empty }: { caption: string; head: string[]; rows: ReactNode[][]; empty: ReactNode }) {
  if (!rows.length) return <p className="empty">{empty}</p>;
  return (
    <div className="table-wrap" role="region" aria-label={caption} tabIndex={0}>
      <table>
        <caption className="sr-only">{caption}</caption>
        <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function Documents({ items, base }: { items: Doc[]; base: "portal" | "ops" }) {
  if (!items.length) return <p className="empty">No files yet.</p>;
  return (
    <ul className="files">
      {items.map((d) => (
        <li key={d.id}>
          <a href={`/api/${base}/documents/${d.id}`} download>{d.filename}</a>{" "}
          <span className="muted">{fileSize(d.size)}{d.customer_visible === false && ", staff only"}</span>
        </li>
      ))}
    </ul>
  );
}

/** The one progress device: a route with the stops a delivery passes through. */
export function RouteLine({ stops, current }: { stops: string[]; current: number | null }) {
  return (
    <ol className="route" aria-label="Order progress">
      {stops.map((s, i) => {
        const state = current === null ? "ahead" : i < current ? "past" : i === current ? "here" : "ahead";
        return (
          <li key={s} className={state} aria-current={state === "here" ? "step" : undefined}>
            <span>{s}</span>
            {state === "past" && <span className="sr-only"> (done)</span>}
          </li>
        );
      })}
    </ol>
  );
}

// Forms

export type FieldDef = {
  name: string;
  label: string;
  type?: "text" | "email" | "tel" | "password" | "date" | "number" | "textarea" | "select" | "checkbox" | "files";
  options?: [string, string][];
  required?: boolean;
  hint?: string;
  value?: string | boolean;
  autoComplete?: string;
  step?: string;
  min?: string;
};
export type Values = Record<string, string>;

export function Field({ def, error, prefix = "" }: { def: FieldDef; error?: string; prefix?: string }) {
  const id = useId();
  const described = [def.hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined;
  const common = {
    id, name: prefix + def.name, required: def.required, "aria-describedby": described, "aria-invalid": error ? true : undefined,
  };
  const type = def.type ?? "text";
  const text = def.value === undefined || typeof def.value === "boolean" ? undefined : def.value;
  let control: ReactNode;
  if (type === "textarea") control = <textarea {...common} rows={3} defaultValue={text} />;
  else if (type === "select") {
    // Options can load after the first render; remount then, so the intended default is selected.
    const ready = def.options?.some(([v]) => v === (text ?? "")) ?? false;
    control = (
      <select key={String(ready)} {...common} defaultValue={ready ? text ?? "" : ""}>
        {!def.options?.some(([v]) => v === "") && !(ready && text) && <option value="">Choose…</option>}
        {def.options?.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    );
  } else if (type === "files")
    control = <input {...common} type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.xlsx,.docx,.csv,.txt" />;
  else if (type === "checkbox") control = <input {...common} type="checkbox" defaultChecked={def.value === true} />;
  else
    control = (
      <input {...common} type={type} defaultValue={text} autoComplete={def.autoComplete} min={def.min}
        step={type === "number" ? def.step ?? "any" : undefined} inputMode={type === "number" ? "decimal" : undefined} />
    );
  return (
    <div className={`field ${type}`}>
      <label htmlFor={id}>{def.label}{!def.required && type !== "checkbox" && <span className="muted"> (optional)</span>}</label>
      {control}
      {def.hint && <p className="hint" id={`${id}-hint`}>{def.hint}</p>}
      {error && <p className="field-error" id={`${id}-error`}>{error}</p>}
    </div>
  );
}

/** Runs a form action once at a time, and keeps the server's field errors. */
export function useSubmit() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const running = useRef(false);
  const run = async (work: () => Promise<unknown>) => {
    if (running.current) return false;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError("Something went wrong. Try again.", 0, "client", {}));
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export function FormError({ error, known = [] }: { error: ApiError | null; known?: string[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => ref.current?.focus(), [error]);
  if (!error) return null;
  const others = Object.entries(error.fields).filter(([k]) => !known.includes(k) && k !== "request");
  return (
    <div className="notice bad" role="alert" ref={ref} tabIndex={-1}>
      <p>{error.message}</p>
      {others.length > 0 && <ul>{others.map(([k, v]) => <li key={k}>{words(k)}: {v}</li>)}</ul>}
    </div>
  );
}

export function ActionForm({ fields, submit, onSubmit, done, danger }: {
  fields: FieldDef[]; submit: string; onSubmit: (values: Values, files: File[], key: string) => Promise<unknown>; done?: string; danger?: boolean;
}) {
  const { busy, error, run } = useSubmit();
  const [finished, setFinished] = useState(false);
  // Kept until the action succeeds, so retrying after a lost connection cannot repeat it.
  const key = useRef<string | null>(null);
  const handle = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    setFinished(false);
    const data = new FormData(form);
    const values: Values = {};
    for (const f of fields) if (f.type !== "files") values[f.name] = f.type === "checkbox" ? (data.has(f.name) ? "yes" : "") : String(data.get(f.name) ?? "").trim();
    const fileField = fields.find((f) => f.type === "files");
    const files = fileField ? (data.getAll(fileField.name) as File[]).filter((f) => f.size || f.name) : [];
    const current = (key.current ??= requestKey());
    if (await run(() => onSubmit(values, files, current))) {
      key.current = null;
      form.reset();
      setFinished(true);
    }
  };
  return (
    <form className="form" onSubmit={handle}>
      <FormError error={error} known={fields.map((f) => f.name)} />
      {fields.map((f) => <Field key={f.name} def={f} error={error?.fields[f.name]} />)}
      <div className="actions">
        <button className={danger ? "danger" : undefined} disabled={busy}>{busy ? "Working…" : submit}</button>
        <span role="status" className="done">{finished && (done ?? "Saved")}</span>
      </div>
    </form>
  );
}

/** A secondary action that opens in place. */
export function Reveal({ title, children, open }: { title: string; children: ReactNode; open?: boolean }) {
  return <details className="reveal" open={open}><summary>{title}</summary><div>{children}</div></details>;
}

export function ActionButton({ children, action, quiet }: { children: ReactNode; action: () => Promise<unknown>; quiet?: boolean }) {
  const { busy, error, run } = useSubmit();
  return (
    <span className="action">
      <button type="button" className={quiet ? "quiet" : undefined} disabled={busy} onClick={() => run(action)}>{children}</button>
      {error && <span role="alert" className="field-error">{error.message}</span>}
    </span>
  );
}

/** Copies an address, for sending by hand. */
export function CopyButton({ text, children }: { text: string; children: ReactNode }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="action">
      <button type="button" className="quiet" onClick={async () => { await navigator.clipboard.writeText(text); setCopied(true); }}>{children}</button>
      <span role="status" className="done">{copied && "Copied"}</span>
    </span>
  );
}

export function Thread({ messages, me }: { messages: import("@/lib/types").Message[]; me: "customer" | "staff" }) {
  if (!messages.length) return <p className="empty">No messages yet.</p>;
  return (
    <ol className="thread">
      {messages.map((m) => (
        <li key={m.id} className={m.internal ? "internal" : m.from_customer === (me === "customer") ? "own" : ""}>
          <p className="who"><strong>{m.author}</strong> <time dateTime={m.created_at}>{new Date(m.created_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}</time>
            {m.internal && <em> Internal note</em>}{m.channel && m.channel !== "portal" && <span> by {m.channel}</span>}</p>
          <p className="body">{m.body}</p>
        </li>
      ))}
    </ol>
  );
}
