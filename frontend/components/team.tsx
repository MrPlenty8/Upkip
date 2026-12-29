"use client";

import { call, post } from "@/lib/api";
import { label } from "@/lib/format";
import type { Member } from "@/lib/types";
import { ActionButton, ActionForm, Reveal, Status, Table } from "./ui";

/** People in one organization: change access, or invite someone. */
export function People({ members, base, invite, roles, reload, self, readOnly }: {
  members: Member[]; base: string; invite: string; roles: string[]; reload: () => Promise<void>; self?: string; readOnly?: boolean;
}) {
  return (
    <>
      <Table caption="People" head={["Name", "Email", "Role", "Access", ...(readOnly ? [] : ["Change"])]} empty="Nobody has access yet."
        rows={members.map((m) => [m.name, m.email, label(m.role), <Status key="s" value={!m.is_active ? "cancelled" : m.has_password ? "active" : "requested"} text={!m.is_active ? "Removed" : m.has_password ? "Active" : "Invited"} />,
          ...(readOnly ? [] : [m.email === self ? "You" : <ActionButton key="b" quiet action={async () => { await call("PATCH", `${base}/${m.id}`, { is_active: !m.is_active }); await reload(); }}>{m.is_active ? "Remove access" : "Restore access"}</ActionButton>])])} />
      {!readOnly && (
        <Reveal title="Invite someone">
          <ActionForm submit="Send invitation" done="Invitation sent"
            fields={[{ name: "name", label: "Name", required: true }, { name: "email", label: "Email", type: "email", required: true },
              { name: "role", label: "Role", type: "select", required: true, options: roles.map((r) => [r, label(r)]) }]}
            onSubmit={async (v) => { await post(invite, v); await reload(); }} />
        </Reveal>
      )}
    </>
  );
}
