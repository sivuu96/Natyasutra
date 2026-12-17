/** How numbers, prices, dates and lengths read on the site. */
import type { Price } from "./contract.gen";

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", trailingZeroDisplay: "stripIfInteger" });
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function price(p: Price | null | undefined): string | undefined {
  if (!p) return undefined;
  if (p.is_free) return "Free";
  if (p.inr != null) return inr.format(p.inr);
  if (p.usd != null) return usd.format(p.usd);
  return undefined;
}

/** "5 Jan 2027, 6:30 pm". The API sends India time without a zone, so it is read as written, not converted. */
export function dateTime(iso: string | null | undefined): string | undefined {
  const m = iso?.match(/^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/);
  if (!m) return undefined;
  const [, y, mo, d, h, mi] = m;
  const day = `${Number(d)} ${MONTHS[Number(mo) - 1]} ${y}`;
  if (h === undefined) return day;
  const hour = Number(h);
  return `${day}, ${hour % 12 || 12}:${mi} ${hour < 12 ? "am" : "pm"}`;
}

export function date(iso: string | null | undefined): string | undefined {
  return dateTime(iso?.slice(0, 10));
}

/** "45 min", "1 h 5 min", "40 s". */
export function duration(seconds: number | null | undefined): string | undefined {
  if (seconds == null || seconds <= 0) return undefined;
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return rest ? `${Math.floor(minutes / 60)} h ${rest} min` : `${minutes / 60} h`;
}
