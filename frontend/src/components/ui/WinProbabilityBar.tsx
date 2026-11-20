"use client";

import { motion } from "framer-motion";
import { teamColor } from "@/lib/teamColors";

interface WinProbabilityBarProps {
  /** 0..1 */
  homeProb: number;
  homeTeam: string;
  awayTeam: string;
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
          <span className="truncate text-[10.5px] font-bold uppercase tracking-[0.12em] text-muted">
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
          <span className="truncate text-[10.5px] font-bold uppercase tracking-[0.12em] text-muted">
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
      </div>
    </div>
  );
}
