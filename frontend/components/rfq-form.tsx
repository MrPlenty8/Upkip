"use client";

import { type FormEvent, useState } from "react";
import { requestKey, upload } from "@/lib/api";
import { isoDay } from "@/lib/format";
import { Field, FormError, useSubmit } from "./ui";

type Start = { item?: string; quantity?: string; city?: string };

/** Request for quote. The public version also collects contact details and consent. */
export function RfqForm({ isPublic, start = {}, onDone }: { isPublic: boolean; start?: Start; onDone: (r: { id?: string; ref: string }) => void }) {
  const [items, setItems] = useState([0]);
  const [next, setNext] = useState(1);
  const [key] = useState(requestKey);
  const { busy, error, run } = useSubmit();
  const e = error?.fields ?? {};

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "").trim();
    const payload: Record<string, unknown> = {
      destination_country: text("destination_country"), destination_city: text("destination_city"),
      delivery_address: text("delivery_address"), required_date: text("required_date") || null, currency: text("currency"),
      details: text("details"),
      items: items.map((i) => ({
        description: text(`i${i}.description`), quantity: text(`i${i}.quantity`), unit: text(`i${i}.unit`), specifications: text(`i${i}.specifications`),
      })),
    };
    if (isPublic)
      Object.assign(payload, {
        company_name: text("company_name"), contact_name: text("contact_name"), contact_email: text("contact_email"),
        contact_phone: text("contact_phone") || null, preferred_channel: text("preferred_channel"),
        consent_email: data.has("consent_email"), consent_sms: data.has("consent_sms"), consent_whatsapp: data.has("consent_whatsapp"),
      });
    const files = (data.getAll("files") as File[]).filter((f) => f.name);
    await run(async () => {
      onDone(await upload(isPublic ? "/public/rfqs" : "/portal/rfqs", payload, files, { "Idempotency-Key": key },
        isPublic ? { website: text("website") } : {}));
    });
  };

  return (
    <form className="form" style={{ gap: "2.5rem", maxWidth: "none" }} onSubmit={submit}>
      <FormError error={error} />
      <fieldset>
        <legend>What you need</legend>
        {items.map((i, n) => (
          <div className="line-item" key={i} role="group" aria-label={`Item ${n + 1}`}>
            <div className="row">
              <Field prefix={`i${i}.`} def={{ name: "description", label: "Item", required: true, value: n === 0 ? start.item : undefined }} error={e[`items.${n}.description`]} />
              <Field prefix={`i${i}.`} def={{ name: "quantity", label: "Quantity", type: "number", min: "0", required: true, value: n === 0 ? start.quantity : undefined }} error={e[`items.${n}.quantity`]} />
              <Field prefix={`i${i}.`} def={{ name: "unit", label: "Unit", required: true, value: "each" }} error={e[`items.${n}.unit`]} />
            </div>
            <Field prefix={`i${i}.`} def={{ name: "specifications", label: "Specifications", type: "textarea", hint: "Brand, model, size, grade or standard." }} error={e[`items.${n}.specifications`]} />
            {items.length > 1 && <div><button type="button" className="quiet" onClick={() => setItems(items.filter((x) => x !== i))}>Remove item {n + 1}</button></div>}
          </div>
        ))}
        <div><button type="button" className="quiet" onClick={() => { setItems([...items, next]); setNext(next + 1); }}>Add another item</button></div>
        <Field def={{ name: "files", label: "Drawings, photos or lists", type: "files", hint: "Up to 5 files of 10 MB each: PDF, PNG, JPG, XLSX, DOCX, CSV or TXT." }} error={e.files} />
      </fieldset>
      <fieldset>
        <legend>Where and when</legend>
        <div className="pair">
          <Field def={{ name: "destination_city", label: "City", required: true, value: start.city }} error={e.destination_city} />
          <Field def={{ name: "destination_country", label: "Country", required: true, autoComplete: "country-name" }} error={e.destination_country} />
        </div>
        <Field def={{ name: "delivery_address", label: "Delivery address", type: "textarea" }} error={e.delivery_address} />
        <div className="pair">
          <Field def={{ name: "required_date", label: "Needed by", type: "date", min: isoDay(0) }} error={e.required_date} />
          <Field def={{ name: "currency", label: "Quote currency", type: "select", required: true, value: "ZAR", options: [["ZAR", "South African rand"], ["USD", "US dollar"]] }} error={e.currency} />
        </div>
        <Field def={{ name: "details", label: "Anything else we should know", type: "textarea" }} error={e.details} />
      </fieldset>
      {isPublic && (
        <fieldset>
          <legend>How to reach you</legend>
          <div className="pair">
            <Field def={{ name: "company_name", label: "Company", required: true, autoComplete: "organization" }} error={e.company_name} />
            <Field def={{ name: "contact_name", label: "Your name", required: true, autoComplete: "name" }} error={e.contact_name} />
            <Field def={{ name: "contact_email", label: "Email", type: "email", required: true, autoComplete: "email" }} error={e.contact_email} />
            <Field def={{ name: "contact_phone", label: "Phone", type: "tel", autoComplete: "tel", hint: "With country code, for example +27 82 123 4567." }} error={e.contact_phone} />
          </div>
          <div role="group" aria-label="Contact permission" className="form">
            <Field def={{ name: "consent_email", label: "You may email me about this request and any order", type: "checkbox" }} />
            <Field def={{ name: "consent_whatsapp", label: "You may send me WhatsApp updates", type: "checkbox" }} />
            <Field def={{ name: "consent_sms", label: "You may send me SMS updates", type: "checkbox", hint: "Reply STOP at any time to stop WhatsApp or SMS." }} />
            <Field def={{ name: "preferred_channel", label: "Contact me first by", type: "select", required: true, value: "email", options: [["email", "Email"], ["whatsapp", "WhatsApp"], ["sms", "SMS"]] }} error={e.preferred_channel} />
          </div>
          <div className="trap" aria-hidden="true"><label>Website<input name="website" tabIndex={-1} autoComplete="off" /></label></div>
        </fieldset>
      )}
      <div className="actions"><button disabled={busy}>{busy ? "Sending…" : "Send request"}</button></div>
    </form>
  );
}
