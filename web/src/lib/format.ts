import { addDays, format, isSameDay, isToday, isTomorrow, parseISO } from "date-fns";
import type { EventItem } from "../api";

export const DENVER_TZ = "America/Denver";

/** Today's date in Denver as YYYY-MM-DD (independent of the viewer's timezone). */
export function denverToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: DENVER_TZ, year: "numeric", month: "2-digit", day: "2-digit" })
    .format(new Date());
}

export function isoDay(d: Date) {
  return format(d, "yyyy-MM-dd");
}

export function dayFromIso(s: string) {
  return parseISO(s + "T12:00:00");
}

export function addDaysIso(s: string, n: number) {
  return isoDay(addDays(dayFromIso(s), n));
}

/** Event times are stored with Denver offsets; render them as Denver wall-clock time. */
export function wallClock(iso: string) {
  const m = iso.match(/T(\d{2}):(\d{2})/);
  if (!m) return { h: 0, m: 0 };
  return { h: +m[1], m: +m[2] };
}

export function fmtTime(iso: string) {
  const { h, m } = wallClock(iso);
  const ap = h >= 12 ? "pm" : "am";
  const hh = h % 12 || 12;
  return m ? `${hh}:${String(m).padStart(2, "0")} ${ap}` : `${hh} ${ap}`;
}

export function fmtEventTime(e: EventItem) {
  if (e.all_day) return "Time not listed";
  if (e.tags?.includes("doors")) return `Doors ${fmtTime(e.start)}`;   // the source only gives the doors time
  const s = fmtTime(e.start);
  if (e.end && !e.ongoing) {
    // same day, or a late show ending after midnight (within 12 hours): "8 pm – 12:30 am"
    const hours = (new Date(e.end).getTime() - new Date(e.start).getTime()) / 3600e3;
    if (e.end.slice(0, 10) === e.start.slice(0, 10) || (hours > 0 && hours <= 12)) {
      const end = fmtTime(e.end);
      if (end !== s) return `${s} – ${end}`;
    }
  }
  return s;
}

export function relDayLabel(iso: string, today: string) {
  const d = dayFromIso(iso);
  const t = dayFromIso(today);
  if (isSameDay(d, t)) return "Today";
  if (isSameDay(d, addDays(t, 1))) return "Tomorrow";
  return format(d, "EEEE");
}

export function fmtLongDay(iso: string) {
  return format(dayFromIso(iso), "EEEE, MMMM d");
}

export function fmtRange(e: EventItem) {
  const s = dayFromIso(e.start.slice(0, 10));
  const en = e.end ? dayFromIso(e.end.slice(0, 10)) : null;
  if (!en || isSameDay(s, en)) return format(s, "EEE, MMM d");
  return `${format(s, "MMM d")} – ${format(en, "MMM d")}`;
}

export function priceLabel(e: EventItem) {
  if (e.price_type === "free") return "Free";
  if (e.price_min === 0 && e.price_max != null && e.price_max > 0) return `Free–$${Math.round(e.price_max)}`;
  if (e.price_min != null && e.price_min > 0) {
    const lo = Math.round(e.price_min);
    const hi = e.price_max != null ? Math.round(e.price_max) : lo;
    return hi > lo ? `$${lo}–$${hi}` : `$${lo}`;
  }
  if (e.price_type === "paid") return "Ticketed";
  return "Price TBA";
}

export function timeBucket(e: EventItem): "Time not listed" | "Morning" | "Afternoon" | "Evening" | "Late night" {
  if (e.all_day) return "Time not listed";
  const { h } = wallClock(e.start);
  if (h < 12) return "Morning";
  if (h < 17) return "Afternoon";
  if (h < 21) return "Evening";
  return "Late night";
}

export function googleCalUrl(e: EventItem) {
  const fmt = (iso: string) => new Date(iso).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const start = e.start;
  const end = e.end || new Date(new Date(e.start).getTime() + 2 * 3600e3).toISOString();
  const dates = e.all_day
    ? `${e.start.slice(0, 10).replace(/-/g, "")}/${isoDay(addDays(dayFromIso((e.end || e.start).slice(0, 10)), 1)).replace(/-/g, "")}`
    : `${fmt(start)}/${fmt(end)}`;
  const p = new URLSearchParams({
    action: "TEMPLATE", text: e.title, dates, location: [e.venue, e.address].filter(Boolean).join(", "),
    details: `${e.description?.slice(0, 500) || ""}\n\n${e.url}`, ctz: DENVER_TZ,
  });
  return `https://calendar.google.com/calendar/render?${p}`;
}

export function mapsUrl(e: EventItem) {
  const q = e.lat && e.lng ? `${e.lat},${e.lng}` : [e.venue, e.address || "Denver, CO"].filter(Boolean).join(", ");
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}`;
}

export function hostOf(url: string) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}

export { isToday, isTomorrow };

/** " · 5 pm – 8:30 pm" for a multi-day event with daily hours (start time to the end's time), "" if untimed. */
export function dailyHours(e: EventItem) {
  if (e.all_day) return "";
  const a = fmtTime(e.start);
  const b = e.end ? fmtTime(e.end) : "";
  if (a === "12 am" && (!b || b === "12 am" || b === "11 pm" || b === "11:59 pm")) return "";
  return b && b !== a && b !== "11 pm" && b !== "11:59 pm" ? ` · ${a} – ${b}` : ` · from ${a}`;
}
