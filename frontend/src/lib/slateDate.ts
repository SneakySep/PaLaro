/**
 * Slate dates follow US Eastern time, matching the API's `eastern_today`.
 *
 * The browser may be in any timezone (the product targets the Philippines),
 * so "today" and the upcoming horizon must not be derived from local time.
 */

const EASTERN_TZ = "America/New_York";

const easternParts = new Intl.DateTimeFormat("en-US", {
  timeZone: EASTERN_TZ,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** Today's slate date (`YYYY-MM-DD`) in US Eastern time. */
export function easternTodayIso(now: Date = new Date()): string {
  const parts = easternParts.formatToParts(now);
  const year = parts.find((part) => part.type === "year")?.value;
  const month = parts.find((part) => part.type === "month")?.value;
  const day = parts.find((part) => part.type === "day")?.value;
  return `${year}-${month}-${day}`;
}

/** Calendar year of the current Eastern slate date. */
export function easternYear(now: Date = new Date()): number {
  return Number(easternTodayIso(now).slice(0, 4));
}

/** Add whole days to an ISO calendar date without timezone drift. */
export function addIsoDays(iso: string, days: number): string {
  const [year, month, day] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + days, 12));
  const y = date.getUTCFullYear();
  const m = String(date.getUTCMonth() + 1).padStart(2, "0");
  const d = String(date.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}
