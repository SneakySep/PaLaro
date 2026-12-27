interface StatusPillProps {
  status: string;
  className?: string;
}

const TONES: Record<string, string> = {
  active: "border-positive/25 bg-positive-soft text-positive",
  expired: "border-signal/25 bg-signal-soft text-signal",
  suspended: "border-signal/25 bg-signal-soft text-signal",
  pending: "border-gold/30 bg-gold-soft text-gold",
  scheduled: "border-court/25 bg-court-soft text-court",
};

/** Account and access status badge. */
export function StatusPill({ status, className = "" }: StatusPillProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-bold uppercase tracking-[0.1em] ${
        TONES[status] ?? TONES.pending
      } ${className}`}
    >
      {status}
    </span>
  );
}
