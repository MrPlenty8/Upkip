"use client";

import { useParams } from "next/navigation";
import { PublicPage } from "@/components/public";
import { InvoiceBody, PrintButton } from "@/components/seller";
import { Loaded, PageHead, Status, useApi } from "@/components/ui";
import type { Invoice } from "@/lib/types";

export default function LinkedInvoice() {
  const { token } = useParams<{ token: string }>();
  const state = useApi<Invoice>(`/public/invoices/${token}`);
  return (
    <PublicPage>
      <Loaded state={state}>{(i) => (
        <>
          <PageHead title={`Pro forma invoice ${i.ref}`}><Status value={i.status} text={i.status === "issued" ? "To pay" : "Paid"} /></PageHead>
          <InvoiceBody invoice={i} order={i.order.ref} />
          <div className="actions"><PrintButton /></div>
        </>
      )}</Loaded>
    </PublicPage>
  );
}
