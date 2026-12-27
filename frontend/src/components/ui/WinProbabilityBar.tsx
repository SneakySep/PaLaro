"use client";

import { motion } from "framer-motion";
import { teamColor } from "@/lib/teamColors";

interface WinProbabilityBarProps {
  /** 0..1 */
  homeProb: number;
  homeTeam: string;
  awayTeam: string;
  /** Show the break-even decimal odds implied by each side. */
  showFairOdds?: boolean;
}

function fairOdds(prob: number): string {
  if (!Number.isFinite(prob) || prob <= 0) return "—";
  return (1 / prob).toFixed(2);
}

/**
 * Split bar showing each team's win probability in its own brand color.
 *
 * The away team sits on the left and the home team on the right, matching the
 * matchup header on prediction cards. Percentages use the display face so the
 * number, not the color, is the first thing read.
 */
export function WinProbabilityBar({
  homeProb,
  homeTeam,
  awayTeam,
  showFairOdds = true,
}: WinProbabilityBarProps) {
  const clamped = Math.min(Math.max(homeProb, 0), 1);
  const homePct = Math.round(clamped * 100);
  const awayPct = 100 - homePct;

  const home = teamColor(homeTeam);
  const away = teamColor(awayTeam);

  return (
    <div className="w-full">
      <div className="flex items-end justify-between gap-4">
        <div className="flex min-w-0 items-baseline gap-1.5">
          <span className="stat-value text-[32px] text-ink">
            {awayPct}
            <span className="ml-0.5 font-sans text-[15px] font-medium text-muted">
              %
            </span>
          </span>
          <span
            className="h-2 w-2 rounded-[2px]"
            style={{ backgroundColor: away.primary }}
            aria-hidden="true"
          />
          <span className="truncate text-[12px] font-bold uppercase tracking-[0.12em] text-muted">
            {awayTeam}
          </span>
        </div>
        <div className="flex min-w-0 flex-row-reverse items-baseline gap-1.5 text-right">
          <span className="stat-value text-[32px] text-ink">
            {homePct}
            <span className="ml-0.5 font-sans text-[15px] font-medium text-muted">
              %
            </span>
          </span>
          <span
            className="h-2 w-2 rounded-[2px]"
            style={{ backgroundColor: home.primary }}
            aria-hidden="true"
          />
          <span className="truncate text-[12px] font-bold uppercase tracking-[0.12em] text-muted">
            {homeTeam}
          </span>
        </div>
      </div>

      <div
        className="relative mt-2.5 flex h-2.5 w-full gap-px overflow-hidden rounded-[3px] bg-surface-muted"
        role="img"
        aria-label={`${awayTeam} ${awayPct} percent, ${homeTeam} ${homePct} percent`}
      >
        <motion.div
          style={{ backgroundColor: away.primary }}
          initial={{ width: "50%" }}
          animate={{ width: `${awayPct}%` }}
          transition={{ duration: 0.6, ease: "easeOut" }}
        />
        <motion.div
          className="flex-1"
          style={{ backgroundColor: home.primary }}
          initial={{ opacity: 0.85 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.6 }}
        />
        <span
          className="pointer-events-none absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-white/75"
          aria-hidden="true"
        />
      </div>

      {showFairOdds && (
        <div className="mt-1.5 flex items-baseline justify-between gap-2 text-[11px] text-muted">
          <span>
            Fair {awayTeam}{" "}
            <span className="font-semibold tabular-nums text-ink">
              {fairOdds(awayPct / 100)}
            </span>
          </span>
          <span>
            Fair {homeTeam}{" "}
            <span className="font-semibold tabular-nums text-ink">
              {fairOdds(homePct / 100)}
            </span>
          </span>
        </div>
      )}
    </div>
  );
}
