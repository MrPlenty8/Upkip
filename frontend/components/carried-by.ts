import { isoDay } from "@/lib/format";
import type { FieldDef, Values } from "./ui";

/** Who takes the goods: a courier, or our own driver who gets a private link. */
export const CARRIED_BY: FieldDef[] = [
  { name: "driver_name", label: "Our own driver", hint: "Gets a private link for updating the delivery from a phone." },
  { name: "driver_phone", label: "Driver's phone", type: "tel", hint: "With country code, for example +27 82 123 4567." },
  { name: "carrier", label: "Or a courier", hint: "Leave empty when your own driver takes it." },
  { name: "tracking_number", label: "Courier's tracking number" },
  { name: "expected_date", label: "Expected delivery", type: "date", min: isoDay(0) },
];

export const carriedBy = (v: Values) => ({
  driver_name: v.driver_name, driver_phone: v.driver_phone || null, carrier: v.carrier,
  tracking_number: v.tracking_number || null, expected_date: v.expected_date || null,
});
