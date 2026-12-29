"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Loaded, Section, Table, useApi } from "@/components/ui";
import { date } from "@/lib/format";

type Stage = "received" | "sourcing" | "quoted" | "processing" | "shipped" | "delivered";
type Item = {
  id: string; stage: Stage; ref: string; step: string; href: string; problem: string | null;
  customer: string; owner: string | null; received_at: string;
};
type Data = { items: Item[]; closed_without_order: number; delivered_days: number };

const STAGES: [Stage, string][] = [
  ["received", "Received"], ["sourcing", "Sourcing"], ["quoted", "Quoted"],
  ["processing", "Processing"], ["shipped", "On the way"], ["delivered", "Delivered"],
];
const REFRESH_MS = 30_000;

/** Every request from received to delivered. Choosing a stage narrows the list. */
export function Pipeline() {
  const state = useApi<Data>("/ops/pipeline");
  const [stage, setStage] = useState<Stage | null>(null);
  const { reload } = state;
  useEffect(() => {
    const timer = setInterval(() => void reload(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);

  return (
    <Section title="Requests from start to delivery">
      <Loaded state={state}>{({ items, closed_without_order, delivered_days }) => {
        const shown = stage ? items.filter((i) => i.stage === stage) : items.filter((i) => i.stage !== "delivered");
        const chosen = STAGES.find(([key]) => key === stage)?.[1];
        return (
          <>
            <ol className="stages" aria-label="Filter by stage">
              {STAGES.map(([key, text]) => {
                const here = items.filter((i) => i.stage === key);
                const late = here.filter((i) => i.problem).length;
                return (
                  <li key={key}>
                    <button type="button" aria-pressed={stage === key} onClick={() => setStage(stage === key ? null : key)}>
                      <strong>{here.length}</strong>
                      <span>{text}</span>
                      {late > 0 && <span className="overdue">{late} need attention</span>}
                    </button>
                  </li>
                );
              })}
            </ol>
            <p className="muted">
              {chosen ? `Showing: ${chosen}. Choose it again to show all open work.` : "Showing all open work. Choose a stage to narrow the list."}
              {" "}Delivered covers the last {delivered_days} days. Lost or cancelled: {closed_without_order}.
            </p>
            <Table caption="Requests and their progress" head={["Reference", "Customer", "Stage", "Next step", "Owner", "Received"]}
              empty={chosen ? "Nothing is at this stage." : "No open work."}
              rows={shown.map((i) => [
                <Link key="r" href={i.href}>{i.ref}</Link>, i.customer, STAGES.find(([key]) => key === i.stage)?.[1],
                <span key="s">{i.step}{i.problem && <><br /><span className="overdue">{i.problem}</span></>}</span>,
                i.owner ?? "Nobody yet", date(i.received_at),
              ])} />
          </>
        );
      }}</Loaded>
    </Section>
  );
}
