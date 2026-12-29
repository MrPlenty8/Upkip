import type { ReactNode } from "react";
import { Shell } from "@/components/session";

export const metadata = { title: "Operations" };

export default function OpsLayout({ children }: { children: ReactNode }) {
  return (
    <Shell audience="staff" nav={[
      ["/ops", "Today"], ["/ops/rfqs", "Requests", "rfq.view"], ["/ops/quotes", "Quotes", "quote.view"], ["/ops/orders", "Orders", "order.view"],
      ["/ops/tasks", "Tasks", "task.view"], ["/ops/inventory", "Stock", "inventory.view"], ["/ops/suppliers", "Suppliers", "supplier.view"],
      ["/ops/tickets", "Tickets", "ticket.view"], ["/ops/inbox", "Unassigned messages", "message.view"], ["/ops/exceptions", "Exceptions", "exception.view"],
      ["/ops/returns", "Returns", "return.view"], ["/ops/invoices", "Invoices", "invoice.view"], ["/ops/customers", "Customers", "customer.view"],
      ["/ops/failures", "Failures", "failure.view"], ["/ops/audit", "Audit log", "audit.view"], ["/ops/staff", "Staff", "user.manage"],
    ]}>{children}</Shell>
  );
}
