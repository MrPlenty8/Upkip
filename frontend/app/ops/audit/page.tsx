"use client";

import { useState } from "react";
import { Loaded, PageHead, Table, useApi } from "@/components/ui";
import { dateTime, label } from "@/lib/format";

type Entry = { id: number; at: string; actor: string; action: string; entity_type: string; entity_id: string; data: Record<string, unknown> };

export default function Audit() {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const state = useApi<{ total: number; items: Entry[] }>(`/ops/audit?page=${page}&action=${encodeURIComponent(action)}`);
  return (
    <>
      <PageHead title="Audit log" />
      <div className="field" style={{ maxWidth: "24rem", marginBottom: "1.25rem" }}>
        <label htmlFor="act">Action starts with</label>
        <input id="act" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} aria-describedby="act-hint" /><p className="hint" id="act-hint">For example quote or shipment.</p>
      </div>
      <Loaded state={state}>{(d) => (
        <>
          <Table caption="Audit entries" head={["When", "Who", "Action", "Record", "Details"]} empty="No entries match."
            rows={d.items.map((e) => [dateTime(e.at), e.actor, e.action, `${label(e.entity_type)} ${e.entity_id.slice(0, 8)}`, <details key="d"><summary>Show</summary><pre className="pre">{JSON.stringify(e.data, null, 1)}</pre></details>])} />
          <div className="actions" style={{ marginTop: "1rem" }}>
            {page > 1 && <button className="quiet" onClick={() => setPage(page - 1)}>Newer</button>}
            {page * 50 < d.total && <button className="quiet" onClick={() => setPage(page + 1)}>Older</button>}
            <span className="muted">{d.total} entries</span>
          </div>
        </>
      )}</Loaded>
    </>
  );
}
