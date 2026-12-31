import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

export function PublicHead() {
  return (
    <header className="public-head">
      <Link className="brand" href="/"><Image src="/logo.svg" alt="Upkip" width={112} height={52} unoptimized /></Link>
      <Link href="/login">Sign in</Link>
    </header>
  );
}

export function PublicPage({ children, wide }: { children: ReactNode; wide?: boolean }) {
  return (
    <>
      <PublicHead />
      <main className={wide ? "wrap" : "wrap narrow"}>{children}</main>
    </>
  );
}
