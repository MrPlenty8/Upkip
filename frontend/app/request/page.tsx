"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { PublicPage } from "@/components/public";
import { RfqForm } from "@/components/rfq-form";

function Request() {
  const query = useSearchParams();
  const [ref, setRef] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (ref) heading.current?.focus(); }, [ref]);
  if (ref)
    return (
      <>
        <h1 ref={heading} tabIndex={-1}>We received your request</h1>
        <p style={{ marginTop: "1rem" }}>Your reference is <strong>{ref}</strong>. We will review it and contact you with a quote or questions.</p>
      </>
    );
  const start = { item: query.get("item") ?? undefined, quantity: query.get("quantity") ?? undefined, city: query.get("city") ?? undefined };
  return (
    <>
      <div className="page-head"><h1>Request a quote</h1><p className="muted">Describe the items and where they go. Nothing is ordered until you approve a quote.</p></div>
      <RfqForm isPublic start={start} onDone={(r) => setRef(r.ref)} />
    </>
  );
}

export default function Page() {
  return <PublicPage><Suspense><Request /></Suspense></PublicPage>;
}
