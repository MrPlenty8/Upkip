"use client";

import { useParams } from "next/navigation";
import { PublicPage } from "@/components/public";
import { ActionForm, Loaded, PageHead, Section, Thread, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import type { Message } from "@/lib/types";

type Conversation = { title: string; status_label: string; can_reply: boolean; messages: Message[] };

export default function LinkedConversation() {
  const { token } = useParams<{ token: string }>();
  const state = useApi<Conversation>(`/public/conversations/${token}`);
  return (
    <PublicPage>
      <Loaded state={state}>{(c) => (
        <>
          <PageHead title={c.title}><p>{c.status_label}</p></PageHead>
          <Section title="Messages"><Thread messages={c.messages} me="customer" /></Section>
          {c.can_reply && (
            <Section title="Your answer">
              <ActionForm submit="Send" done="Sent" fields={[{ name: "body", label: "Message", type: "textarea", required: true }]}
                onSubmit={async (v) => state.setData(await post<Conversation>(`/public/conversations/${token}/messages`, v))} />
            </Section>
          )}
        </>
      )}</Loaded>
    </PublicPage>
  );
}
