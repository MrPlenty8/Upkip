"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { PublicPage } from "@/components/public";
import { ActionForm } from "@/components/ui";
import { post } from "@/lib/api";

export default function SetPassword() {
  const { token } = useParams<{ token: string }>();
  const [done, setDone] = useState(false);
  return (
    <PublicPage>
      <div className="page-head"><h1>{done ? "Password set" : "Set your password"}</h1></div>
      {done ? <p className="card" role="status">You can now <Link href="/login">log in</Link>.</p> : (
        <ActionForm submit="Set password"
          fields={[{ name: "password", label: "New password", type: "password", required: true, autoComplete: "new-password", hint: "At least 12 characters. A short sentence works well." }]}
          onSubmit={async (v) => { await post("/auth/password/set", { token, password: v.password }); setDone(true); }} />
      )}
    </PublicPage>
  );
}
