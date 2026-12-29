"use client";

import { PublicPage } from "@/components/public";
import { ActionForm } from "@/components/ui";
import { post } from "@/lib/api";

export default function Forgot() {
  return (
    <PublicPage>
      <div className="page-head"><h1>Reset your password</h1></div>
      <ActionForm submit="Send reset link" done="If that address has an account, we sent a link."
        fields={[{ name: "email", label: "Email", type: "email", required: true, autoComplete: "username" }]}
        onSubmit={(v) => post("/auth/password/request", v)} />
    </PublicPage>
  );
}
