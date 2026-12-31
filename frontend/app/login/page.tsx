"use client";

import Link from "next/link";
import { PublicPage } from "@/components/public";
import { ActionForm } from "@/components/ui";
import { post } from "@/lib/api";
import { safeNext } from "@/lib/format";

export default function Login() {
  return (
    <PublicPage>
      <div className="page-head"><h1>Log in</h1></div>
      <ActionForm
        submit="Log in" done="Logged in"
        fields={[
          { name: "email", label: "Email", type: "email", required: true, autoComplete: "username" },
          { name: "password", label: "Password", type: "password", required: true, autoComplete: "current-password" },
        ]}
        onSubmit={async (v) => {
          const { is_staff } = await post<{ is_staff: boolean }>("/auth/login", v);
          const home = is_staff ? "/ops" : "/portal";
          window.location.assign(safeNext(new URLSearchParams(window.location.search).get("next"), home));
        }}
      />
      <p className="aside"><Link href="/forgot-password">Reset your password</Link></p>
      <p className="aside">Accounts are by invitation. New here? <Link href="/request">Request a quote</Link> first.</p>
    </PublicPage>
  );
}
