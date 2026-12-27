"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { getGames } from "@/lib/api";
import { addIsoDays, easternTodayIso } from "@/lib/slateDate";
import type { Game } from "@/lib/types";
import { teamColor } from "@/lib/teamColors";
import { TeamBadge } from "@/components/ui/TeamBadge";

interface SlateRailProps {
  onSelect: (game: Game) => void;
}

function dateLabel(iso: string): string {
  const today = easternTodayIso();
  if (iso === today) return "Today";
  if (iso === addIsoDays(today, 1)) return "Tomorrow";
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function TeamLine({
  abbr,
  score,
  winner,
  final,
}: {
  abbr: string;
  score: number | null;
  winner: boolean;
  final: boolean;
}) {
  return (
    <div className="flex items-center gap-2">
      <TeamBadge abbr={abbr} size="xs" />
      <span
        className={`text-[11.5px] font-semibold ${
          final && !winner ? "text-muted" : "text-ink"
        }`}
      >
        {abbr}
      </span>
      {winner && (
        <span
          className="h-1 w-1 rounded-full"
          style={{ backgroundColor: teamColor(abbr).primary }}
          aria-hidden="true"
        />
      )}
      <span
        className={`stat-value ml-auto text-[15px] ${
          final && !winner ? "text-muted" : "text-ink"
        }`}
      >
        {score ?? "–"}
      </span>
    </div>
  );
}

/**
 * NBA-style scoreboard ticker.
 *
 * It uses the ordinary games list rather than the expensive prediction
 * endpoint, so the rail stays cheap on every dashboard tab. Upcoming games are
 * shown first; when the slate is empty it falls back to recent finals.
 */
export function SlateRail({ onSelect }: SlateRailProps) {
  const gamesQuery = useQuery({
    queryKey: ["slate-rail"],
    queryFn: () => getGames({ limit: 40 }),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
  });

  const games = useMemo(() => {
    const list = gamesQuery.data?.games ?? [];
    const today = easternTodayIso();
    const upcoming = list
      .filter((game) => game.status === "scheduled" && game.date >= today)
      .sort((a, b) => a.date.localeCompare(b.date));
    if (upcoming.length > 0) return upcoming.slice(0, 10);
    return list
      .filter((game) => game.status === "final")
      .sort((a, b) => b.date.localeCompare(a.date))
      .slice(0, 10);
  }, [gamesQuery.data]);

  return (
    <section aria-label="Around the league" className="mb-7">
      <div className="mb-2.5 flex items-center justify-between gap-3">
        <p className="eyebrow">Around the league</p>
        <Link
          href="/dashboard?tab=browse"
          className="inline-flex min-h-9 items-center gap-1 text-[11.5px] font-medium text-muted transition-colors hover:text-ink"
        >
          Full archive
          <svg
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M9 18l6-6-6-6" />
          </svg>
        </Link>
      </div>

      <div
        className="no-scrollbar -mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:-mx-8 sm:px-8"
        aria-busy={gamesQuery.isLoading || gamesQuery.isFetching}
      >
        {gamesQuery.isLoading &&
          Array.from({ length: 6 }).map((_, index) => (
            <div
              key={index}
              className="h-[86px] w-[172px] shrink-0 rounded-xl border border-line bg-surface p-3"
            >
              <div className="skeleton h-2.5 w-16 rounded" />
              <div className="skeleton mt-3 h-3.5 w-20 rounded" />
              <div className="skeleton mt-2 h-3.5 w-16 rounded" />
            </div>
          ))}

        {!gamesQuery.isLoading && gamesQuery.isError && (
          <div className="flex h-[86px] w-full items-center justify-between gap-3 rounded-xl border border-signal/25 bg-signal-soft px-4 text-[12px] text-signal">
            <span>Couldn&apos;t load the league slate.</span>
            <button
              type="button"
              onClick={() => gamesQuery.refetch()}
              disabled={gamesQuery.isFetching}
              className="btn min-h-10 shrink-0"
            >
              {gamesQuery.isFetching ? "Retrying…" : "Try again"}
            </button>
          </div>
        )}

        {!gamesQuery.isLoading && gamesQuery.isSuccess && games.length === 0 && (
          <div className="flex h-[86px] w-full items-center justify-center rounded-xl border border-dashed border-line-strong bg-surface/60 text-[12px] text-muted">
            No games loaded yet.
          </div>
        )}

        {games.map((game) => {
          const final = game.status === "final";
          const hasScore = game.home_points != null && game.away_points != null;
          const homeWon =
            final && hasScore && game.home_points! > game.away_points!;
          const awayWon =
            final && hasScore && game.away_points! > game.home_points!;

          return (
            <button
              key={game.game_id}
              type="button"
              onClick={() => onSelect(game)}
              aria-label={`${game.away_team} at ${game.home_team}, ${game.date}`}
              aria-haspopup="dialog"
              className="group flex w-[172px] shrink-0 flex-col gap-1.5 rounded-xl border border-line bg-surface px-3 py-2.5 text-left transition-colors hover:border-court/40 hover:bg-court-soft/40"
            >
              <span className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
                  {dateLabel(game.date)}
                </span>
                <span
                  className={`text-[11px] font-bold uppercase tracking-[0.12em] ${
                    final ? "text-muted" : "text-court"
                  }`}
                >
                  {final ? "Final" : "Upcoming"}
                </span>
              </span>
              <TeamLine
                abbr={game.away_team}
                score={final ? game.away_points : null}
                winner={awayWon}
                final={final}
              />
              <TeamLine
                abbr={game.home_team}
                score={final ? game.home_points : null}
                winner={homeWon}
                final={final}
              />
            </button>
          );
        })}
      </div>
    </section>
  );
}
