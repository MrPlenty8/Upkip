"use client";

import { ActionForm, type FieldDef, Loaded, PageHead, useApi } from "@/components/ui";
import { call } from "@/lib/api";
import { plainDecimal } from "@/lib/format";

type Profile = Record<string, string | number | boolean | null>;

const FIELDS: FieldDef[] = [
  { name: "company_name", label: "Company name", required: true },
  { name: "address", label: "Address", type: "textarea" },
  { name: "email", label: "Email customers can write to", type: "email" },
  { name: "phone", label: "Phone" },
  { name: "registration_number", label: "Company registration number" },
  { name: "vat_number", label: "VAT number", hint: "Printed as typed. Invoices stay pro forma: no VAT is calculated." },
  { name: "bank_details", label: "Bank details for payments", type: "textarea", hint: "Printed on every invoice. Until this is filled in, invoices wait for you instead of going out." },
  { name: "quote_terms", label: "Usual quote terms", type: "textarea", hint: "Filled in on every new quote. You can change them per quote." },
  { name: "markup_pct", label: "Usual markup in percent", type: "number", min: "0", required: true, hint: "Customer price = your cost plus this." },
  { name: "freight_price", label: "Usual delivery charge in ZAR", type: "number", min: "0", required: true },
  { name: "quote_valid_days", label: "Quotes stay valid for (days)", type: "number", min: "1", step: "1", required: true },
  { name: "delivery_days", label: "Usual delivery time (days)", type: "number", min: "0", step: "1" },
  { name: "invoice_when", label: "Make the invoice", type: "select", required: true, options: [["accepted", "When the customer accepts the quote"], ["delivered", "After delivery"]] },
  { name: "invoice_due_days", label: "Invoices are due after (days)", type: "number", min: "0", step: "1", required: true },
  { name: "send_invoices", label: "Send invoices to customers automatically", type: "checkbox" },
];

export default function Business() {
  const state = useApi<Profile>("/ops/business");
  return (
    <>
      <PageHead title="Company details" />
      <p>Fill this in once. Every quote and invoice then starts ready-made.</p>
      <Loaded state={state}>{(p) => (
        <ActionForm key={JSON.stringify(p)} submit="Save details"
          fields={FIELDS.map((f) => ({ ...f, value: typeof p[f.name] === "boolean" ? (p[f.name] as boolean) : ["markup_pct", "freight_price"].includes(f.name) ? plainDecimal(String(p[f.name])) : String(p[f.name] ?? "") }))}
          onSubmit={async (v) => state.setData(await call<Profile>("PUT", "/ops/business", {
            ...v, delivery_days: v.delivery_days ? Number(v.delivery_days) : null, quote_valid_days: Number(v.quote_valid_days),
            invoice_due_days: Number(v.invoice_due_days), send_invoices: v.send_invoices === "yes",
          }))} />
      )}</Loaded>
    </>
  );
}
