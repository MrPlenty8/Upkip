"use client";

import { useParams } from "next/navigation";
import { useSession } from "@/components/session";
import { People } from "@/components/team";
import { ActionForm, Facts, Loaded, PageHead, Reveal, Section, Status, useApi } from "@/components/ui";
import { call } from "@/lib/api";
import type { Member, Org } from "@/lib/types";

export default function Customer() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const state = useApi<Org & { members: Member[] }>(`/ops/customers/${id}`);
  return (
    <Loaded state={state}>{(o) => (
      <>
        <PageHead title={o.name} back={["/ops/customers", "All customers"]}><Status value={o.is_active ? "active" : "cancelled"} text={o.is_active ? "Active" : "Inactive"} /></PageHead>
        <Facts items={[["Country", o.country || "Not set"], ["Currency", o.currency]]} />
        <Section title="People"><People members={o.members} base={`/ops/customers/${id}/members`} invite={`/ops/customers/${id}/invite`} roles={["customer_admin", "customer_user"]} reload={state.reload} readOnly={!can("customer.manage")} /></Section>
        {can("customer.manage") && <Reveal title="Edit customer"><ActionForm submit="Save customer" fields={[{ name: "name", label: "Company", required: true, value: o.name }, { name: "country", label: "Country", value: o.country }, { name: "is_active", label: "Active", type: "checkbox", value: o.is_active, hint: "Turning this off signs everyone out and blocks access." }]} onSubmit={async (v) => { await call("PATCH", `/ops/customers/${id}`, { ...v, is_active: v.is_active === "yes" }); await state.reload(); }} /></Reveal>}
      </>
    )}</Loaded>
  );
}
