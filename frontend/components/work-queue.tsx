"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Loaded, Section, Table, useApi } from "@/components/ui";
import { dateTime } from "@/lib/format";

type Item = {
  area: string; action: string; ref: string; href: string; customer: string | null;
  due_at: string | null; overdue: boolean; owner: string | null;
};
const REFRESH_MS = 30_000;

/** What the signed-in person should do next, most urgent first. */
export function WorkQueue() {
  const state = useApi<Item[]>("/ops/queue");
  const [area, setArea] = useState<string | null>(null);
  const { reload } = state;
  useEffect(() => {
    const timer = setInterval(() => void reload(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);

  return (
    <Section title="Do this next">
      <Loaded state={state}>{(items) => {
        const areas = [...new Set(items.map((i) => i.area))];
        const chosen = area && areas.includes(area) ? area : null;
        const late = items.filter((i) => i.overdue).length;
        const shown = chosen ? items.filter((i) => i.area === chosen) : items;
        return (
          <>
            <p className={late ? "overdue" : "muted"}>
              {items.length === 0 ? "You are up to date." : `${items.length} waiting for you, ${late} overdue.`}
            </p>
            {areas.length > 1 && (
              <div className="chips" role="group" aria-label="Filter by area">
                {[null, ...areas].map((a) => (
                  <button key={a ?? "all"} type="button" className="quiet" aria-pressed={chosen === a} onClick={() => setArea(a)}>
                    {a ?? "Everything"} ({a ? items.filter((i) => i.area === a).length : items.length})
                  </button>
                ))}
              </div>
            )}
            {items.length > 0 && (
              <Table caption="Work waiting for you" head={["Action", "Reference", "Customer", "Due", "Owner"]} empty="Nothing here."
                rows={shown.map((i) => [
                  <Link key="a" href={i.href}>{i.action}</Link>, i.ref, i.customer ?? "",
                  <span key="d" className={i.overdue ? "overdue" : ""}>{i.due_at ? `${i.overdue ? "Overdue, " : ""}${dateTime(i.due_at)}` : "No deadline"}</span>,
                  i.owner ?? "Nobody yet",
                ])} />
            )}
          </>
        );
      }}</Loaded>
    </Section>
  );
}
