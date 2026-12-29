"use client";

import { useId } from "react";
import { label } from "@/lib/format";

export function Filter({ value, options, onChange, name = "Show" }: { value: string; options: (string | [string, string])[]; onChange: (v: string) => void; name?: string }) {
  const id = useId();
  return (
    <div style={{ display: "flex", gap: "0.6rem", alignItems: "center" }}>
      <label htmlFor={id} style={{ margin: 0 }}>{name}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} style={{ width: "auto" }}>
        {options.map((o) => (typeof o === "string" ? <option key={o} value={o}>{label(o)}</option> : <option key={o[0]} value={o[0]}>{o[1]}</option>))}
      </select>
    </div>
  );
}
