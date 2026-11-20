interface PlanBadgeProps {
  planKey: string;
  name: string;
  className?: string;
}

const TONES: Record<string, string> = {
  starter: "border-line bg-surface-muted text-muted",
  pro: "border-court/25 bg-court-soft text-court",
  elite: "border-gold/30 bg-gold-soft text-gold",
};

/** Tier badge with a distinct treatment per plan. */
export function PlanBadge({ planKey, name, className = "" }: PlanBadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[9.5px] font-bold uppercase tracking-[0.1em] ${
        TONES[planKey] ?? TONES.starter
      } ${className}`}
    >
      {name}
    </span>
  );
}
