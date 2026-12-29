"use client";

import { useSession } from "@/components/session";
import { ActionForm, type FieldDef, Loaded, PageHead, Reveal, Section, Status, Table, useApi, type Values } from "@/components/ui";
import { call, post } from "@/lib/api";
import type { Supplier } from "@/lib/types";

const fields = (s?: Supplier): FieldDef[] => [
  { name: "name", label: "Company", required: true, value: s?.name }, { name: "contact_name", label: "Contact person", value: s?.contact_name },
  { name: "email", label: "Email", type: "email", required: true, value: s?.email }, { name: "phone", label: "Phone", type: "tel", value: s?.phone ?? "" },
  { name: "country", label: "Country", value: s?.country }, { name: "notes", label: "Notes", type: "textarea", value: s?.notes },
  { name: "is_active", label: "We buy from this supplier", type: "checkbox", value: s?.is_active ?? true },
];
const body = (v: Values) => ({ ...v, phone: v.phone || null, is_active: v.is_active === "yes" });

export default function Suppliers() {
  const { can } = useSession();
  const state = useApi<Supplier[]>("/ops/suppliers");
  return (
    <>
      <PageHead title="Suppliers" />
      <p className="notice">Supplier names are private. Messages to customers that contain one are blocked.</p>
      <Loaded state={state}>{(rows) => (
        <>
          <Table caption="Suppliers" head={["Company", "Contact", "Email", "Country", "Status"]} empty="Add your first supplier to request prices."
            rows={rows.map((s) => [s.name, s.contact_name || "Not set", s.email, s.country || "Not set", <Status key="s" value={s.is_active ? "active" : "cancelled"} text={s.is_active ? "Active" : "Inactive"} />])} />
          {can("supplier.manage") && (
            <Section title="Change suppliers">
              <Reveal title="Add a supplier"><ActionForm submit="Add supplier" done="Added" fields={fields()} onSubmit={async (v) => { await post("/ops/suppliers", body(v)); await state.reload(); }} /></Reveal>
              {rows.map((s) => <Reveal key={s.id} title={`Edit ${s.name}`}><ActionForm submit="Save supplier" fields={fields(s)} onSubmit={async (v) => { await call("PUT", `/ops/suppliers/${s.id}`, body(v)); await state.reload(); }} /></Reveal>)}
            </Section>
          )}
        </>
      )}</Loaded>
    </>
  );
}
