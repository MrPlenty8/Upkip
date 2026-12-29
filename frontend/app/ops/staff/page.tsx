"use client";

import { useSession } from "@/components/session";
import { People } from "@/components/team";
import { Loaded, PageHead, useApi } from "@/components/ui";
import type { Member } from "@/lib/types";

export default function Staff() {
  const { me } = useSession();
  const state = useApi<{ members: Member[]; roles: string[] }>("/ops/staff");
  return (
    <>
      <PageHead title="Staff" />
      <Loaded state={state}>{(d) => <People members={d.members} base="/ops/staff" invite="/ops/staff" roles={d.roles} reload={state.reload} self={me.email} />}</Loaded>
    </>
  );
}
