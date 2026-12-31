"use client";

import { useParams } from "next/navigation";
import { PublicPage } from "@/components/public";
import { ActionButton, Loaded, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { money } from "@/lib/format";

type Practice = { reference: string; amount: string; currency: string; paid: boolean };

export default function PracticePayment() {
  const { id } = useParams<{ id: string }>();
  const state = useApi<Practice>(`/public/practice-payments/${id}`);
  return (
    <PublicPage>
      <div className="page-head"><h1>Practice payment</h1></div>
      <p className="notice warn">This is a test page. No money moves and no card details are needed.</p>
      <Loaded state={state}>
        {(p) => p.paid ? <p className="card" role="status">Invoice {p.reference} is paid.</p> : (
          <div className="card">
            <p>Invoice {p.reference}: <strong>{money(p.amount, p.currency)}</strong></p>
            <ActionButton action={async () => {
              await post(`/public/practice-payments/${id}`);
              await new Promise((r) => setTimeout(r, 2500));
              await state.reload();
            }}>Simulate payment</ActionButton>
          </div>
        )}
      </Loaded>
    </PublicPage>
  );
}
