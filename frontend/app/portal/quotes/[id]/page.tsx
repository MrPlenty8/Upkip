"use client";

import { useParams } from "next/navigation";
import { QuoteView } from "@/components/quote";
import { useSession } from "@/components/session";
import { Loaded, useApi } from "@/components/ui";
import type { CustomerQuote } from "@/lib/types";

export default function Quote() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const state = useApi<CustomerQuote>(`/portal/quotes/${id}`);
  return (
    <div className="narrow">
      <Loaded state={state}>{(q) => <QuoteView quote={q} canDecide={can("portal.quote_decide")} path={`/portal/quotes/${id}/decision`} onChange={state.setData} back={["/portal/quotes", "All quotes"]} />}</Loaded>
    </div>
  );
}
