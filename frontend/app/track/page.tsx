"use client";

import { useRouter } from "next/navigation";
import type { FormEvent } from "react";
import { PublicPage } from "@/components/public";

export default function Track() {
  const router = useRouter();
  const go = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const code = String(new FormData(e.currentTarget).get("code") ?? "").trim();
    if (code) router.push(`/t/${encodeURIComponent(code)}`);
  };
  return (
    <PublicPage>
      <header className="page-head"><h1>Track your order</h1><p>Use the tracking number from our messages.</p></header>
      <form className="form" onSubmit={go}>
        <div className="field"><label htmlFor="code">Tracking number</label><input id="code" name="code" required maxLength={40} placeholder="TRK-XXXXX-XXXXX" autoComplete="off" autoCapitalize="characters" /></div>
        <div className="actions"><button>Track order</button></div>
      </form>
    </PublicPage>
  );
}
