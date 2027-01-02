export type Doc = { id: string; kind: string; filename: string; size: number; created_at: string; customer_visible?: boolean };
export type Message = { id: string; body: string; author: string; from_customer: boolean; internal?: boolean; channel?: string; created_at: string };
export type PricedLine = { line_no: number; description: string; quantity: string; unit: string; unit_price: string; line_total: string };
export type RfqItem = { id: string; line_no: number; description: string; quantity: string; unit: string; specifications: string };

export type Session = {
  id: string; name: string; email: string; phone: string | null; preferred_channel: string; role: string;
  organization: { id: string; name: string }; is_staff: boolean; permissions: string[]; consents: Record<string, boolean>; outreach_url: string;
};

export type Seller = { company_name: string; address: string; email: string; phone: string; registration_number: string; vat_number: string; bank_details?: string };
export type TrackedShipment = {
  id: string; ref: string; carrier: string; tracking_number: string | null; status_label: string; expected_date: string | null;
  events: { status_label: string; occurred_at: string; location: string }[];
};
export type QuoteDraft = {
  fulfillment_mode: "owned" | "procure"; currency: string; valid_until: string; expected_delivery: string | null; assumptions: string;
  internal_notes: string; freight_cost: string; freight_price: string; markup_pct: string;
  lines: { description: string; quantity: string; unit: string; unit_price: string | null; unit_cost: string | null; cost_currency: string; fx_rate: string; supplier_request_id: string | null; inventory_item_id: string | null; source: string }[];
};
export type CustomerQuote = {
  seller: Seller; tracking_code: string | null;
  id: string; ref: string; version: number; status: string; status_label: string; currency: string; total: string;
  valid_until: string; expected_delivery: string | null; rfq_id: string; rfq_ref: string; company_name: string; freight: string;
  terms: string; tax_note: string; can_decide: boolean; order: { id: string; ref: string } | null; lines: PricedLine[];
};

export type OfferLine = { rfq_item_id: string; description: string; unit_cost: string; lead_time_days: number | null; minimum_quantity: string | null };
export type SupplierRequest = {
  id: string; ref: string; supplier: { id: string; name: string }; status: string; deadline: string; overdue: boolean;
  currency: string | null; freight_cost: string | null; notes: string; lines: OfferLine[];
};
export type QuoteLine = PricedLine & {
  unit_cost: string; cost_currency: string; fx_rate: string; supplier_request_id: string | null; inventory_item_id: string | null;
};
export type QuoteVersion = {
  id: string; ref: string; version: number; status: string; fulfillment_mode: "owned" | "procure"; currency: string;
  valid_until: string; expected_delivery: string | null; assumptions: string; internal_notes: string; freight_cost: string;
  freight_price: string; total: string; total_cost: string; margin_pct: string; needs_exception_approval: boolean;
  approval_reasons: string[]; review_note: string | null; created_by_id: string; submitted_by_id: string | null;
  rfq: { id: string; ref: string }; customer: string; lines: QuoteLine[]; created_at: string;
};
export type StaffRfq = {
  id: string; ref: string; status: string; company_name: string; priority: string; source: string; customer: string | null;
  org_id: string | null; owner: string | null; owner_id: string | null; due_at: string; overdue: boolean; next_action: string;
  created_at: string; summary: string; item_count: number; contact_name: string; contact_email: string; contact_phone: string | null;
  destination_country: string; destination_city: string; delivery_address: string; required_date: string | null; currency: string;
  details: string; suggested_customer: { id: string; name: string } | null; items: RfqItem[]; messages: Message[]; documents: Doc[];
};
export type Task = {
  id: string; kind: string; status: string; owner_role: string; assignee: string | null; assignee_id: string | null; due_at: string;
  overdue: boolean; next_action: string; order: { id: string; ref: string; customer: string; priority: string; promised_date: string | null };
};
export type StaffOrder = {
  id: string; ref: string; customer: string; status: string; customer_status: string; fulfillment_mode: string; priority: string;
  promised_date: string | null; owner: string | null; summary: string; rfq_id: string; delivery_address: string; po_number: string;
  currency: string | null; total: string | null; tracking_code: string; tracking_url: string;
  tickets: { id: string; ref: string; subject: string; status: string; messages: number }[];
  lines: { id: string; line_no: number; description: string; quantity: string; unit: string; reserved: string; picked: string; packed: string; shipped: string; stock: { id: string; sku: string; location: string } | null }[];
  tasks: Task[];
  purchase_orders: { id: string; ref: string; status: string; expected_date: string; supplier: string | null; currency: string | null; lines: { id: string; order_line_id: string; description: string; unit: string; quantity: string; received: string; unit_cost: string | null }[] }[];
  packages: { id: string; ref: string; status: string; weight_kg: string | null; length_cm: string | null; width_cm: string | null; height_cm: string | null; packed_by: string; checked_by: string | null; quality_note: string; lines: { order_line_id: string; description: string; quantity: string }[]; documents: Doc[] }[];
  shipments: { id: string; ref: string; carrier: string; tracking_number: string | null; status: string; expected_date: string | null; received_by: string; driver: { name: string; phone: string | null; url: string | null } | null; tracking: { status: string; occurred_at: string; location: string; internal_note: string; source: string }[]; documents: Doc[] }[];
  exceptions: { id: string; ref: string; kind: string; status: string; severity: string; next_action: string }[];
  events: { at: string; text: string; customer_text: string | null; actor: string }[];
  documents: Doc[]; invoices: { id: string; ref: string; status: string }[];
};
export type StaffTicket = {
  id: string; ref: string; subject: string; category: string; priority: string; status: string; customer: string; assignee: string | null;
  assignee_id: string | null; sla: { state: string; due_at: string | null; next_action?: string }; order: { id: string; ref: string } | null;
  about: string | null; opened_by: string; resolution_code: string | null; resolution_summary: string | null; resolution_codes: string[]; messages: Message[]; documents: Doc[];
};
export type StaffDirectory = { members: { id?: string; user_id: string; name: string; role: string; is_active: boolean; email?: string }[]; roles: string[] };
export type StockItem = { id: string; sku: string; name: string; unit: string; location: string; on_hand: string; reserved: string; available: string; reorder_level: string; low: boolean };
export type Supplier = { id: string; name: string; contact_name: string; email: string; phone: string | null; country: string; notes: string; is_active: boolean };
export type Org = { id: string; name: string; country: string; currency: string; is_active: boolean };
export type Member = { id: string; name: string; email: string; role: string; is_active: boolean; has_password: boolean };
export type Invoice = {
  id: string; ref: string; status: string; currency: string; total: string; due_date: string; issued_at: string | null; paid_at: string | null;
  order: { id: string; ref: string }; customer?: string; company_name: string; paid_amount: string; outstanding: string; tax_note: string;
  po_number: string; freight: string; payment_url: string | null; lines: PricedLine[]; seller: Seller;
  payments?: { at: string; source: string; reference: string; amount: string; currency: string; status: string; note: string }[];
};
