"use client";

import type { Game } from "@/lib/types";
import { teamColor } from "@/lib/teamColors";
import { TeamBadge } from "./ui/TeamBadge";

interface GameCardProps {
  game: Game;
}

function formatDate(iso: string): string {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function TeamRow({
  abbr,
  name,
  won,
  points,
  showScore,
}: {
  abbr: string;
  name: string;
  won: boolean;
  points: number | null;
  showScore: boolean;
}) {
  const color = teamColor(abbr);

  return (
    <div className="flex items-center gap-2">
      <TeamBadge abbr={abbr} size="sm" />
      <span
        className={`font-display w-9 shrink-0 text-[13px] font-bold tracking-[0.01em] ${
          won ? "text-ink" : "text-muted"
        }`}
      >
        {abbr}
      </span>
      <span
        className={`min-w-0 flex-1 truncate text-[12px] ${
          won ? "font-medium text-ink" : "text-muted"
        }`}
      >
        {name}
      </span>
      {won && (
        <span
          className="h-1.5 w-1.5 shrink-0 rounded-full"
          style={{ backgroundColor: color.primary }}
          aria-hidden="true"
        />
      )}
      {showScore && (
        <span
          className={`stat-value w-8 shrink-0 text-right text-[18px] ${
            won ? "text-ink" : "text-muted"
          }`}
        >
          {points}
        </span>
      )}
    </div>
  );
}

/**
 * A completed or scheduled game row.
 *
 * The winner is marked with a card-edge bar in its brand color plus a bolder
 * score, so it survives dark mode and color-blind viewing.
 */
export function GameCard({ game }: GameCardProps) {
  const isFinal = game.status === "final";
  const hasScore = game.home_points != null && game.away_points != null;
  const homeWon = isFinal && hasScore && game.home_points! > game.away_points!;
  const awayWon = isFinal && hasScore && game.away_points! > game.home_points!;

  const home = teamColor(game.home_team);
  const away = teamColor(game.away_team);
  const winnerColor = homeWon ? home.primary : awayWon ? away.primary : null;
  const isLive =
    !isFinal && game.status != null && /live|progress/i.test(game.status);

  return (
    <div className="relative overflow-hidden rounded-[10px] border border-line bg-surface px-3 py-2.5 transition-colors group-hover:border-line-strong group-hover:bg-surface-muted/40">
      {winnerColor && (
        <span
          className="absolute inset-y-2.5 left-0 w-[3px] rounded-r-full"
          style={{ backgroundColor: winnerColor }}
          aria-hidden="true"
        />
      )}

      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <TeamRow
            abbr={game.away_team}
            name={away.name}
            won={awayWon}
            points={game.away_points}
            showScore={hasScore}
          />
          <TeamRow
            abbr={game.home_team}
            name={home.name}
            won={homeWon}
            points={game.home_points}
            showScore={hasScore}
          />
        </div>

        <div className="flex w-14 shrink-0 flex-col items-end gap-1 border-l border-line pl-3">
          <span className="text-[11px] font-bold uppercase tracking-[0.1em] text-muted">
            {formatDate(game.date)}
          </span>
          <span
            className={`text-[11px] font-bold uppercase tracking-[0.1em] ${
              isFinal ? "text-muted" : isLive ? "text-signal" : "text-court"
            }`}
          >
            {isFinal ? "Final" : game.status}
          </span>
        </div>
      </div>
    </div>
  );
}
