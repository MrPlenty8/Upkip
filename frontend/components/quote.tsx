"use client";

import Link from "next/link";
import { upload } from "@/lib/api";
import { date, money, quantity } from "@/lib/format";
import type { CustomerQuote, PricedLine } from "@/lib/types";
import { SellerBlock } from "./seller";
import { ActionForm, Facts, PageHead, Reveal, Section, Status, Table } from "./ui";

export function PriceTable({ lines, freight, total, currency, note }: { lines: PricedLine[]; freight: string; total: string; currency: string; note: string }) {
  return (
    <>
      <Table caption="Quoted items" head={["Item", "Quantity", "Unit price", "Total"]} empty=""
        rows={lines.map((l) => [l.description, `${quantity(l.quantity)} ${l.unit}`, money(l.unit_price, currency), money(l.line_total, currency)])} />
      <dl className="totals">
        <div><dt>Freight</dt><dd>{money(freight, currency)}</dd></div>
        <div className="sum"><dt>Total</dt><dd>{money(total, currency)}</dd></div>
      </dl>
      <p className="muted" style={{ marginTop: "0.75rem" }}>{note}</p>
    </>
  );
}

/** Customer view of a quote, from the portal or from a secure link. */
export function QuoteView({ quote, path, viaLink, canDecide, onChange, back }: {
  quote: CustomerQuote; path: string; viaLink?: boolean; canDecide: boolean; onChange: (q: CustomerQuote) => void; back?: [string, string];
}) {
  const who = viaLink
    ? [
        { name: "name", label: "Your name", required: true, autoComplete: "name" },
        { name: "email", label: "Your email", type: "email" as const, required: true, autoComplete: "email" },
      ]
    : [];
  const decide = (decision: string) => async (v: Record<string, string>, files: File[]) =>
    onChange(await upload<CustomerQuote>(path, { decision, ...v }, files));
  return (
    <>
      <PageHead title={`Quote ${quote.ref}`} back={back}><Status value={quote.status} text={quote.status_label} /></PageHead>
      {quote.order && (
        <div className="notice good" role="status">
          <p>You approved this quote. Your order is {viaLink ? <strong>{quote.order.ref}</strong> : <Link href={`/portal/orders/${quote.order.id}`}>{quote.order.ref}</Link>}.{viaLink && <> <Link href={`/t/${quote.tracking_code}`}>Follow your order</Link></>}</p>
        </div>
      )}
      <SellerBlock seller={quote.seller} />
      <Facts items={[["Prepared for", quote.company_name], ["Request", quote.rfq_ref], ["Valid until", date(quote.valid_until)], ["Expected delivery", date(quote.expected_delivery)]]} />
      <Section title="Prices"><PriceTable lines={quote.lines} freight={quote.freight} total={quote.total} currency={quote.currency} note={quote.tax_note} /></Section>
      {quote.terms && <Section title="Terms"><p className="pre">{quote.terms}</p></Section>}
      {quote.can_decide && !canDecide && <p className="notice">Only an administrator of your company can approve quotes.</p>}
      {quote.can_decide && canDecide && (
        <Section title="Your decision">
          <ActionForm submit="Accept quote" done="Accepted" onSubmit={decide("accepted")}
            fields={[...who,
              { name: "po_number", label: "Purchase order number" },
              { name: "files", label: "Purchase order file", type: "files" }]} />
          <div style={{ marginTop: "1.5rem" }}>
            <Reveal title="Ask for changes">
              <ActionForm submit="Request changes" onSubmit={decide("revision_requested")}
                fields={[...who, { name: "comment", label: "What should change?", type: "textarea", required: true }]} />
            </Reveal>
            <Reveal title="Decline">
              <ActionForm submit="Decline quote" danger onSubmit={decide("declined")}
                fields={[...who, { name: "comment", label: "Reason", type: "textarea" }]} />
            </Reveal>
          </div>
        </Section>
      )}
    </>
  );
}
