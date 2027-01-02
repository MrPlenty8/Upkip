const SYMBOL: Record<string, string> = { ZAR: "R", USD: "US$" };

/** Format an exact decimal string without passing it through a float. */
export function decimal(value: string, minPlaces = 0): string {
  const negative = value.startsWith("-");
  const [whole, fraction = ""] = value.replace("-", "").split(".");
  const trimmed = fraction.replace(/0+$/, "").padEnd(minPlaces, "0");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");
  return `${negative ? "\u2212" : ""}${grouped}${trimmed ? `.${trimmed}` : ""}`;
}

export const quantity = (value: string | number) => decimal(String(value));

export function money(value: string | null | undefined, currency: string | null | undefined): string {
  if (value == null || !currency) return "Hidden";
  return `${SYMBOL[currency] ?? `${currency}\u00a0`}\u00a0${decimal(value, 2)}`.replace(/\u00a0+/g, "\u00a0");
}

const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const DATE_TIME = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** Calendar dates have no time zone, so they are read as local dates. */
export function date(value: string | null | undefined): string {
  if (!value) return "Not set";
  return DATE.format(new Date(value.length === 10 ? `${value}T00:00:00` : value));
}

export const dateTime = (value: string | null | undefined) => (value ? DATE_TIME.format(new Date(value)) : "Not set");

/** "damaged_or_wrong_item" -> "Damaged or wrong item" */
export function label(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const isoDay = (offset: number) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export const fileSize = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

/** Only follow redirects to a path on this site. */
export const safeNext = (next: string | null, fallback: string) =>
  next && /^\/(?![/\\])/.test(next) ? next : fallback;

/** "120.0000" -> "120", for an input. Empty stays empty. */
export const plainDecimal = (value: string | null | undefined) =>
  !value ? "" : value.includes(".") ? value.replace(/0+$/, "").replace(/\.$/, "") : value;
