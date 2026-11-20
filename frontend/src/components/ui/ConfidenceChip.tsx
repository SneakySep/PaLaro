interface ConfidenceChipProps {
  /** Home-team win probability, 0..1. */
  probability: number;
  team: string;
  className?: string;
}

function confidence(probability: number): {
  label: string;
  tone: string;
} {
  const edge = Math.abs(probability - 0.5);
  if (edge >= 0.18) {
    return {
      label: "Strong lean",
      tone: "border-court/30 bg-court text-white",
    };
  }
  if (edge >= 0.08) {
    return {
      label: "Solid lean",
      tone: "border-court/25 bg-court-soft text-court",
    };
  }
  return {
    label: "Lean",
    tone: "border-line bg-surface-muted text-muted",
  };
}

/** Plain-language confidence, so the card is not only a percentage. */
export function ConfidenceChip({
  probability,
  team,
  className = "",
}: ConfidenceChipProps) {
  const { label, tone } = confidence(probability);
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10.5px] font-semibold ${tone} ${className}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-70" aria-hidden="true" />
      {label} {team}
    </span>
  );
}
