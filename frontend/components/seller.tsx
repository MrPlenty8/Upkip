"use client";

import { date, money } from "@/lib/format";
import type { Invoice, Seller } from "@/lib/types";
import { PriceTable } from "./quote";
import { Facts, Section } from "./ui";

export function SellerBlock({ seller: s }: { seller: Seller }) {
  return (
    <address className="seller">
      <strong>{s.company_name}</strong>
      {s.address && <span className="pre">{s.address}</span>}
      {s.registration_number && <span>Registration number: {s.registration_number}</span>}
      {s.vat_number && <span>VAT number: {s.vat_number}</span>}
      {(s.phone || s.email) && <span>{[s.phone, s.email].filter(Boolean).join(", ")}</span>}
    </address>
  );
}

export const PrintButton = () => <button type="button" className="quiet" onClick={() => window.print()}>Print or save as PDF</button>;

/** The same invoice for a customer with a login and one with only a link. */
export function InvoiceBody({ invoice: i, order }: { invoice: Invoice; order: React.ReactNode }) {
  return (
    <>
      <SellerBlock seller={i.seller} />
      <Facts items={[["Billed to", i.company_name], ["Order", order], ["Your purchase order", i.po_number || "None"], ["Due", date(i.due_date)]]} />
      <Section title="Amount"><PriceTable lines={i.lines} freight={i.freight} total={i.total} currency={i.currency} note={i.tax_note} /></Section>
      {i.status === "issued" && (
        <Section title="Payment">
          <p>Outstanding: <strong>{money(i.outstanding, i.currency)}</strong></p>
          {i.payment_url && <p><a className="button" href={i.payment_url}>Pay this invoice</a></p>}
          {i.seller.bank_details
            ? <><p className="pre">{i.seller.bank_details}</p><p>Use <strong>{i.ref}</strong> as the payment reference.</p></>
            : !i.payment_url && <p className="muted">Contact us for payment details and quote {i.ref}.</p>}
        </Section>
      )}
    </>
  );
}
