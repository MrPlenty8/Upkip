import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

const Logo = () => <Image src="/logo.svg" alt="Upkip" width={138} height={64} unoptimized />;

export function PublicHead() {
  return (
    <header className="public-head">
      <Link className="brand" href="/"><Logo /></Link>
      <Link className="button light" href="/login">Log in</Link>
    </header>
  );
}

/** Frame for every page seen before logging in. It carries the look of the landing page. */
export function PublicPage({ children }: { children: ReactNode }) {
  return (
    <div className="public">
      <PublicHead />
      <main className="wrap">{children}</main>
      <footer>
        <Logo />
        <nav aria-label="Footer"><Link href="/request">Start Shipping</Link><Link href="/login">Track shipment</Link></nav>
        <p>© 2026 Upkip</p>
      </footer>
    </div>
  );
}

/** A truck that fills up as the shipment is described. Decorative: the form says the same in words. */
export function Rig({ item, quantity, city }: { item?: string; quantity?: string; city?: string }) {
  const crates = item ? Math.min(12, Math.max(1, Math.round(Number(quantity) || 1))) : 0;
  return (
    <div className="rig" aria-hidden="true">
      <div className="trailer">
        <span className="cargo">{item || "Your goods here"}</span>
        <span className="crates">{Array.from({ length: crates }, (_, n) => <b key={n} />)}</span>
      </div>
      <div className="cab" />
      <i /><i /><i />
      {city && <span className="sign">To {city}</span>}
    </div>
  );
}
