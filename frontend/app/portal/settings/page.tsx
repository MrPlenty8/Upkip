"use client";

import { useSession } from "@/components/session";
import { People } from "@/components/team";
import { ActionButton, ActionForm, Loaded, PageHead, Section, Status, Table, useApi } from "@/components/ui";
import { call, post } from "@/lib/api";
import type { Member } from "@/lib/types";

const CHANNELS: [string, string][] = [["email", "Email"], ["whatsapp", "WhatsApp"], ["sms", "SMS"]];

function Team() {
  const { me } = useSession();
  const state = useApi<Member[]>("/portal/team");
  return (
    <Section title="Team">
      <Loaded state={state}>{(rows) => <People members={rows} base="/portal/team" invite="/portal/team" roles={["customer_admin", "customer_user"]} reload={state.reload} self={me.email} />}</Loaded>
    </Section>
  );
}

export default function Settings() {
  const { me, can, reload } = useSession();
  return (
    <>
      <PageHead title="Settings" />
      <Section title="Contact details">
        <ActionForm key={`${me.phone}${me.preferred_channel}`} submit="Save details"
          fields={[
            { name: "phone", label: "Phone", type: "tel", value: me.phone ?? "", hint: "With country code, for example +27 82 123 4567." },
            { name: "preferred_channel", label: "Contact me first by", type: "select", required: true, value: me.preferred_channel, options: CHANNELS },
          ]}
          onSubmit={async (v) => { await call("PATCH", "/auth/me", { phone: v.phone || null, preferred_channel: v.preferred_channel }); reload(); }} />
      </Section>
      <Section title="Updates you receive">
        <p>We use the first allowed channel, starting with your preference. Everything also appears in this portal.</p>
        <Table caption="Notification permission" head={["Channel", "Permission", "Change"]} empty=""
          rows={CHANNELS.map(([c, name]) => [name, <Status key="s" value={me.consents[c] ? "active" : "off"} text={me.consents[c] ? "On" : "Off"} />,
            <ActionButton key="b" quiet action={async () => { await post("/auth/me/consent", { channel: c, opted_in: !me.consents[c] }); reload(); }}>Turn {name} {me.consents[c] ? "off" : "on"}</ActionButton>])} />
      </Section>
      {can("portal.team") && <Team />}
    </>
  );
}
