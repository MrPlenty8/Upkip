"use client";

import { useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useRef, useState } from "react";
import { PublicPage, Rig } from "@/components/public";
import { RfqForm } from "@/components/rfq-form";

function Request() {
  const query = useSearchParams();
  const [ref, setRef] = useState("");
  const start = { item: query.get("item") ?? undefined, quantity: query.get("quantity") ?? undefined, city: query.get("city") ?? undefined };
  const [load, setLoad] = useState(start);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (ref) heading.current?.focus(); }, [ref]);
  if (ref)
    return (
      <>
        <div className="page-head"><h1 ref={heading} tabIndex={-1}>We received your request</h1></div>
        <Rig {...load} />
        <p className="card">Your reference is <strong>{ref}</strong>. We will review it and contact you with a quote or questions.</p>
      </>
    );
  const describe = (event: FormEvent<HTMLDivElement>) => {
    const form = (event.target as HTMLInputElement).form;
    if (!form) return;
    const text = (name: string) => String(new FormData(form).get(name) ?? "").trim();
    setLoad({ item: text("i0.description"), quantity: text("i0.quantity"), city: text("destination_city") });
  };
  return (
    <>
      <div className="page-head"><h1>Request a quote</h1><p className="muted">Nothing is ordered until you approve a quote.</p></div>
      <Rig {...load} />
      <div onInput={describe}><RfqForm isPublic start={start} onDone={(r) => setRef(r.ref)} /></div>
    </>
  );
}

export default function Page() {
  return <PublicPage><Suspense><Request /></Suspense></PublicPage>;
}
