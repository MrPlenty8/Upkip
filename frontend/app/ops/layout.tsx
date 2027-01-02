import type { ReactNode } from "react";
import { Shell } from "@/components/session";

export const metadata = { title: "Operations" };

export default function OpsLayout({ children }: { children: ReactNode }) {
  return (
    <Shell audience="staff" nav={[
      ["/ops", "Today"],
      ["/ops/rfqs", "Requests", "rfq.view", "Sales"], ["/ops/quotes", "Quotes", "quote.view", "Sales"],
      ["/ops/customers", "Customers", "customer.view", "Sales"], ["/ops/suppliers", "Suppliers", "supplier.view", "Sales"],
      ["/ops/orders", "Orders", "order.view", "Fulfilment"], ["/ops/tasks", "Tasks", "task.view", "Fulfilment"],
      ["/ops/inventory", "Stock", "inventory.view", "Fulfilment"], ["/ops/returns", "Returns", "return.view", "Fulfilment"],
      ["/ops/tickets", "Tickets", "ticket.view", "Support"], ["/ops/inbox", "Unassigned messages", "message.view", "Support"],
      ["/ops/outbox", "Ready messages", "message.manage", "Support"], ["/ops/exceptions", "Exceptions", "exception.view", "Support"],
      ["/ops/invoices", "Invoices", "invoice.view", "Money"],
      ["/ops/business", "Company details", "settings.manage", "Admin"], ["/ops/failures", "Failures", "failure.view", "Admin"], ["/ops/audit", "Audit log", "audit.view", "Admin"],
      ["/ops/staff", "Staff", "user.manage", "Admin"],
    ]}>{children}</Shell>
  );
}
