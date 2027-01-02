"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, type ReactNode, useContext, useEffect } from "react";
import { post } from "@/lib/api";
import type { Session } from "@/lib/types";
import { Loaded, useApi } from "./ui";

const Context = createContext<{ me: Session; can: (p: string) => boolean; reload: () => void } | null>(null);

export function useSession() {
  const value = useContext(Context);
  if (!value) throw new Error("useSession outside a signed-in page");
  return value;
}

// Items sharing a group show as one menu entry, with tabs across the top of the page.
type NavItem = [href: string, label: string, permission?: string, group?: string];

/** Signed-in frame. The API enforces access; this only hides what a role cannot use. */
export function Shell({ audience, nav, children }: { audience: "customer" | "staff"; nav: NavItem[]; children: ReactNode }) {
  const state = useApi<Session>("/auth/me");
  const router = useRouter();
  const path = usePathname();
  const signedOut = state.error?.status === 401;
  const wrongPlace = state.data && state.data.is_staff !== (audience === "staff");
  useEffect(() => {
    if (signedOut) router.replace(`/login?next=${encodeURIComponent(path)}`);
    else if (wrongPlace) router.replace(audience === "staff" ? "/portal" : "/ops");
  }, [signedOut, wrongPlace, router, path, audience]);

  if (signedOut || wrongPlace) return <main className="wrap"><p role="status">Taking you to the right page…</p></main>;
  return (
    <Loaded state={state}>
      {(me) => {
        const can = (p: string) => me.permissions.includes(p);
        const root = nav[0][0];
        const allowed = nav.filter(([, , p]) => !p || can(p));
        const current = allowed.find(([href]) => (href === root ? path === href : path.startsWith(href)));
        const menu = allowed.filter(([, , , g], i) => !g || allowed.findIndex((n) => n[3] === g) === i);
        const tabs = current?.[3] ? allowed.filter((n) => n[3] === current[3]) : [];
        return (
          <Context.Provider value={{ me, can, reload: state.reload }}>
            <a className="skip" href="#main">Skip to content</a>
            <div className={`shell ${audience}`}>
              <div className="side">
                <Link className="brand" href={root}><Image src="/logo.svg" alt="Upkip" width={112} height={52} unoptimized /></Link>
                <nav aria-label="Main">
                  <ul>
                    {menu.map(([href, text, , group]) => {
                      const active = group ? current?.[3] === group : current?.[0] === href;
                      return <li key={href}><Link href={href} aria-current={active ? "page" : undefined}>{group ?? text}</Link></li>;
                    })}
                    {me.outreach_url && <li><a href={me.outreach_url} target="_blank" rel="noreferrer">Outreach AI</a></li>}
                  </ul>
                </nav>
                <div className="account">
                  <p>{me.name}<br /><span>{me.organization.name}</span></p>
                  <button className="quiet" onClick={async () => { await post("/auth/logout").catch(() => {}); window.location.assign("/login"); }}>Log out</button>
                </div>
              </div>
              <main id="main" tabIndex={-1}>
                {tabs.length > 1 && (
                  <nav className="tabs" aria-label={current?.[3]}>
                    {tabs.map(([href, text]) => <Link key={href} href={href} aria-current={current?.[0] === href ? "page" : undefined}>{text}</Link>)}
                  </nav>
                )}
                {children}
              </main>
            </div>
          </Context.Provider>
        );
      }}
    </Loaded>
  );
}
