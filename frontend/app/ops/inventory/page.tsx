"use client";

import { useState } from "react";
import { useSession } from "@/components/session";
import { ActionForm, Loaded, PageHead, Reveal, Section, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { quantity } from "@/lib/format";
import type { StockItem } from "@/lib/types";

export default function Inventory() {
  const { can } = useSession();
  const [search, setSearch] = useState("");
  const state = useApi<StockItem[]>(`/ops/inventory?search=${encodeURIComponent(search)}`);
  const items = state.data ?? [];
  return (
    <>
      <PageHead title="Stock" />
      <div className="field" style={{ maxWidth: "24rem", marginBottom: "1.25rem" }}><label htmlFor="find">Find an item</label><input id="find" type="search" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
      <Loaded state={state}>{(rows) => (
        <Table caption="Stock items" head={["Item code", "Name", "Location", "On hand", "Reserved", "Available", "Level"]} empty="No stock items match."
          rows={rows.map((i) => [i.sku, i.name, i.location || "Not set", `${quantity(i.on_hand)} ${i.unit}`, quantity(i.reserved), quantity(i.available), <Status key="s" value={i.low ? "at_risk" : "on_track"} text={i.low ? "Low" : "Enough"} />])} />
      )}</Loaded>
      {can("inventory.manage") && (
        <Section title="Change stock">
          <Reveal title="Correct a count">
            <ActionForm submit="Save correction"
              fields={[{ name: "item", label: "Item", type: "select", required: true, options: items.map((i) => [i.id, `${i.sku}, ${i.name}`]) }, { name: "delta", label: "Change in quantity", type: "number", required: true, hint: "Use a minus sign to remove stock." }, { name: "reason", label: "Reason", required: true }]}
              onSubmit={async (v, _, key) => { await post(`/ops/inventory/${v.item}/adjust`, { delta: v.delta, reason: v.reason, request_key: key }); await state.reload(); }} />
          </Reveal>
          <Reveal title="Add a stock item">
            <ActionForm submit="Add item"
              fields={[{ name: "sku", label: "Item code", required: true }, { name: "name", label: "Name", required: true }, { name: "unit", label: "Unit", required: true, value: "each" }, { name: "location", label: "Location" }, { name: "reorder_level", label: "Warn when available falls to", type: "number", min: "0", value: "0" }]}
              onSubmit={async (v) => { await post("/ops/inventory", { ...v, reorder_level: v.reorder_level || "0" }); await state.reload(); }} />
          </Reveal>
        </Section>
      )}
    </>
  );
}
