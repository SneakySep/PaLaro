import type { PropDirection, PropLeg, PropStat } from "./types";
import { PROP_STATS } from "./types";

export const STAT_SHORT: Record<PropStat, string> = {
  points: "PTS",
  rebounds: "REB",
  assists: "AST",
  fg3_made: "3PM",
  pra: "PRA",
};

export const STAT_LABEL: Record<PropStat, string> = {
  points: "Points",
  rebounds: "Rebounds",
  assists: "Assists",
  fg3_made: "Threes",
  pra: "PTS + REB + AST",
};

export const MAX_PARLAY_LEGS = 10;

export function isPropStat(value: string): value is PropStat {
  return (PROP_STATS as readonly string[]).includes(value);
}

export function legKey(playerId: number, stat: PropStat): string {
  return `${playerId}:${stat}`;
}

function isHalfLine(value: number): boolean {
  if (!Number.isFinite(value) || value <= 0) return false;
  const scaled = value * 2;
  const nearest = Math.round(scaled);
  return Math.abs(scaled - nearest) < 1e-9 && nearest % 2 !== 0;
}

/**
 * Read the parlay legs out of `?parlay=id:stat:line:direction,...`.
 *
 * Invalid entries are ignored so a stale or hand-edited URL can never make the
 * slip unpriceable. Duplicate player/market pairs keep their first occurrence,
 * and the API's 10-leg cap is enforced before the request is built.
 */
export function parseLegsParam(value: string): PropLeg[] {
  if (!value.trim()) return [];
  const legs: PropLeg[] = [];
  const seen = new Set<string>();

  for (const chunk of value.split(",")) {
    const [rawId, rawStat, rawLine, rawDirection] = chunk.split(":");
    if (!rawId || !rawStat || !rawLine) continue;
    const playerId = Number(rawId);
    const line = Number(rawLine);
    const stat = rawStat.trim();
    const direction = (rawDirection?.trim() || "over") as PropDirection;
    if (!Number.isInteger(playerId) || playerId <= 0) continue;
    if (!isPropStat(stat) || !isHalfLine(line)) continue;
    if (direction !== "over" && direction !== "under") continue;
    const key = legKey(playerId, stat);
    if (seen.has(key)) continue;
    seen.add(key);
    legs.push({ player_id: playerId, stat, line, direction });
    if (legs.length >= MAX_PARLAY_LEGS) break;
  }
  return legs;
}

export function serializeLegs(legs: PropLeg[]): string {
  return legs
    .map((leg) => `${leg.player_id}:${leg.stat}:${leg.line}:${leg.direction}`)
    .join(",");
}

export function parseDecimalOdds(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 1 ? parsed : null;
}

/** Keep a numeric text field to digits and at most two decimal places. */
export function sanitizeDecimalOdds(value: string): string {
  const cleaned = value.replace(/[^0-9.]/g, "");
  const [whole, ...fraction] = cleaned.split(".");
  if (fraction.length === 0) return whole.slice(0, 6);
  return `${whole.slice(0, 6)}.${fraction.join("").slice(0, 2)}`;
}

export function formatPercent(value: number, digits = 1): string {
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatSignedPercent(value: number, digits = 1): string {
  const percent = value * 100;
  const sign = percent > 0 ? "+" : "";
  return `${sign}${percent.toFixed(digits)}%`;
}

export function formatOdds(value: number): string {
  return value.toFixed(2);
}

export function formatSlateDate(iso: string): {
  weekday: string;
  monthDay: string;
} {
  const date = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(date.getTime())) {
    return { weekday: iso, monthDay: "" };
  }
  return {
    weekday: date.toLocaleDateString("en-US", { weekday: "short" }),
    monthDay: date.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
    }),
  };
}
