"use client";

import { useParams } from "next/navigation";
import { PublicPage } from "@/components/public";
import { QuoteView } from "@/components/quote";
import { Loaded, useApi } from "@/components/ui";
import type { CustomerQuote } from "@/lib/types";

export default function LinkedQuote() {
  const { token } = useParams<{ token: string }>();
  const state = useApi<CustomerQuote>(`/public/quotes/${token}`);
  return (
    <PublicPage>
      <Loaded state={state}>{(q) => <QuoteView quote={q} viaLink canDecide path={`/public/quotes/${token}/decision`} onChange={state.setData} />}</Loaded>
    </PublicPage>
  );
}
