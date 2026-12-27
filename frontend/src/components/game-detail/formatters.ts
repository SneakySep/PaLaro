export function formatStatus(status: string): string {
  if (status === "final") return "Final";
  if (status === "scheduled") return "Scheduled";
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export function formatMinutes(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

export function formatCount(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return String(Math.round(value));
}

export function formatProjection(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return value.toFixed(1);
}

export function formatShooting(made: number | null, attempted: number | null): string {
  if (made == null && attempted == null) return "—";
  return `${made ?? 0}-${attempted ?? 0}`;
}

export function formatMarketLine(value: number | null, signed = true): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const rounded = Math.abs(value) < 0.05 ? 0 : value;
  return `${signed && rounded > 0 ? "+" : ""}${rounded.toFixed(1)}`;
}

export function formatEv(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value >= 0 ? "+" : ""}${(value * 100).toFixed(1)}%`;
}
