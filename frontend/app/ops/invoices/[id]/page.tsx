"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { PriceTable } from "@/components/quote";
import { PrintButton, SellerBlock } from "@/components/seller";
import { useSession } from "@/components/session";
import { ActionButton, ActionForm, Facts, Loaded, PageHead, Reveal, Section, Status, Table, useApi } from "@/components/ui";
import { post } from "@/lib/api";
import { date, dateTime, label, money } from "@/lib/format";
import type { Invoice } from "@/lib/types";

export default function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const state = useApi<Invoice>(`/ops/invoices/${id}`);
  const act = async (name: string, body?: object) => state.setData(await post<Invoice>(`/ops/invoices/${id}/${name}`, body));
  return (
    <Loaded state={state}>{(i) => (
      <>
        <PageHead title={`Pro forma invoice ${i.ref}`} back={["/ops/invoices", "All invoices"]}><Status value={i.status} /><PrintButton /></PageHead>
        <SellerBlock seller={i.seller} />
        {!i.seller.bank_details && <p className="notice warn">This invoice has no bank details, so the customer cannot see where to pay. <Link href="/ops/business">Add them under Company details</Link>.</p>}
        <Facts items={[["Customer", i.customer], ["Order", <Link key="o" href={`/ops/orders/${i.order.id}`}>{i.order.ref}</Link>], ["Due", date(i.due_date)], ["Paid", money(i.paid_amount, i.currency)], ["Outstanding", money(i.outstanding, i.currency)]]} />
        <Section title="Amount"><PriceTable lines={i.lines} freight={i.freight} total={i.total} currency={i.currency} note={i.tax_note} /></Section>
        <Section title="Payments"><Table caption="Payments" head={["When", "Source", "Amount", "Status", "Note"]} empty="No payments yet." rows={(i.payments ?? []).map((p) => [dateTime(p.at), label(p.source), money(p.amount, p.currency), <Status key="s" value={p.status} />, p.note || "None"])} /></Section>
        {can("invoice.manage") && ["draft", "issued"].includes(i.status) && (
          <Section title="Actions">
            {i.status === "draft" && <ActionButton action={() => act("issue")}>Issue to customer</ActionButton>}
            {i.status === "issued" && <Reveal title="Record a bank payment"><ActionForm submit="Record payment" fields={[{ name: "amount", label: "Amount", type: "number", min: "0", required: true, value: i.outstanding }, { name: "reference", label: "Bank reference", required: true }]} onSubmit={(v) => act("payments", v)} /></Reveal>}
            <Reveal title="Void"><ActionForm danger submit="Void invoice" fields={[{ name: "reason", label: "Reason", required: true }]} onSubmit={(v) => act("void", v)} /></Reveal>
          </Section>
        )}
      </>
    )}</Loaded>
  );
}
