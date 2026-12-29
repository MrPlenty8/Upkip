"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { PriceTable } from "@/components/quote";
import { Facts, Loaded, PageHead, Section, Status, useApi } from "@/components/ui";
import { date, money } from "@/lib/format";
import type { Invoice } from "@/lib/types";

export default function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const state = useApi<Invoice>(`/portal/invoices/${id}`);
  return (
    <div className="narrow">
      <Loaded state={state}>{(i) => (
        <>
          <PageHead title={`Pro forma invoice ${i.ref}`} back={["/portal/invoices", "All invoices"]}><Status value={i.status} text={i.status === "issued" ? "To pay" : "Paid"} /></PageHead>
          <Facts items={[["Billed to", i.company_name], ["Order", <Link key="o" href={`/portal/orders/${i.order.id}`}>{i.order.ref}</Link>], ["Your purchase order", i.po_number || "None"], ["Due", date(i.due_date)]]} />
          <Section title="Amount"><PriceTable lines={i.lines} freight={i.freight} total={i.total} currency={i.currency} note={i.tax_note} /></Section>
          {i.status === "issued" && (
            <Section title="Payment">
              <p>Outstanding: <strong>{money(i.outstanding, i.currency)}</strong></p>
              {i.payment_url ? <a className="button" href={i.payment_url}>Pay this invoice</a> : <p className="muted">Contact us for payment details and quote {i.ref}.</p>}
            </Section>
          )}
        </>
      )}</Loaded>
    </div>
  );
}
