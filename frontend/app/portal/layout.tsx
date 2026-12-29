import type { ReactNode } from "react";
import { Shell } from "@/components/session";

export const metadata = { title: "Customer portal" };

export default function PortalLayout({ children }: { children: ReactNode }) {
  return (
    <Shell audience="customer" nav={[
      ["/portal", "Overview"], ["/portal/requests", "Requests"], ["/portal/quotes", "Quotes"], ["/portal/orders", "Orders"],
      ["/portal/tickets", "Support"], ["/portal/invoices", "Invoices", "portal.invoice"], ["/portal/settings", "Settings"],
    ]}>{children}</Shell>
  );
}
