"use client";

import { date, dateTime } from "@/lib/format";
import type { TrackedShipment } from "@/lib/types";
import { Status, Table } from "./ui";

export function ShipmentList({ shipments, packages }: { shipments: TrackedShipment[]; packages?: (id: string) => number }) {
  if (!shipments.length) return <p className="empty">Shipment details appear here once your order is dispatched.</p>;
  return shipments.map((s) => {
    const count = packages?.(s.id);
    return (
      <div key={s.id} style={{ marginBottom: "1.5rem" }}>
        <h3>{s.ref} <Status value={s.status_label.toLowerCase().replaceAll(" ", "_")} text={s.status_label} /></h3>
        <p>{s.carrier}{s.tracking_number && <>, tracking number <strong>{s.tracking_number}</strong></>}.{count !== undefined && ` ${count} package${count === 1 ? "" : "s"}.`}{s.expected_date && ` Expected ${date(s.expected_date)}.`}</p>
        <Table caption={`Tracking for ${s.ref}`} head={["When", "Update", "Place"]} empty="" rows={s.events.map((e) => [dateTime(e.occurred_at), e.status_label, e.location || "Not given"])} />
      </div>
    );
  });
}
