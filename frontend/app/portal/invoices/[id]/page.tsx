"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { InvoiceBody, PrintButton } from "@/components/seller";
import { Loaded, PageHead, Status, useApi } from "@/components/ui";
import type { Invoice } from "@/lib/types";

export default function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const state = useApi<Invoice>(`/portal/invoices/${id}`);
  return (
    <div className="narrow">
      <Loaded state={state}>{(i) => (
        <>
          <PageHead title={`Pro forma invoice ${i.ref}`} back={["/portal/invoices", "All invoices"]}><Status value={i.status} text={i.status === "issued" ? "To pay" : "Paid"} /><PrintButton /></PageHead>
          <InvoiceBody invoice={i} order={<Link href={`/portal/orders/${i.order.id}`}>{i.order.ref}</Link>} />
        </>
      )}</Loaded>
    </div>
  );
}
