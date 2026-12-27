"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { getPublicPreview } from "@/lib/api";
import { TeamBadge } from "@/components/ui/TeamBadge";

export function PreviewBoard() {
  const previewQuery = useQuery({
    queryKey: ["public", "preview"],
    queryFn: getPublicPreview,
    staleTime: 5 * 60_000,
  });

  const games = previewQuery.data?.games ?? [];

  return (
    <div className="panel overflow-hidden">
      <div className="flex items-center justify-between gap-3 border-b border-line bg-league px-4 py-3 text-league-ink">
        <div className="flex items-center gap-2">
          <span className="relative flex h-2 w-2" aria-hidden="true">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-signal opacity-60" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-signal" />
          </span>
          <p className="text-[11px] font-bold uppercase tracking-[0.16em]">
            Free board · Today
          </p>
        </div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-league-muted">
          {previewQuery.isSuccess
            ? `${games.length} game${games.length === 1 ? "" : "s"}`
            : "Preview"}
        </p>
      </div>

      <div className="divide-y divide-line">
        {previewQuery.isLoading &&
          Array.from({ length: 3 }).map((_, index) => (
            <div key={index} className="flex items-center gap-3 px-4 py-4">
              <div className="skeleton h-9 w-9 rounded-lg" />
              <div className="flex-1">
                <div className="skeleton h-3 w-28 rounded" />
                <div className="skeleton mt-2 h-2.5 w-20 rounded" />
              </div>
              <div className="skeleton h-8 w-16 rounded" />
            </div>
          ))}

        {previewQuery.isError && (
          <div className="px-4 py-8 text-center">
            <p className="text-[13px] font-semibold text-ink">
              Preview unavailable
            </p>
            <p className="mt-1 text-[12px] leading-5 text-muted">
              We couldn&apos;t load today&apos;s free board. Try again, or
              create an account to get the full seven-day board.
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              <button
                type="button"
                onClick={() => previewQuery.refetch()}
                disabled={previewQuery.isFetching}
                className="btn min-h-10"
              >
                {previewQuery.isFetching ? "Retrying…" : "Try again"}
              </button>
              <Link href="/signup" className="btn btn-primary min-h-10">
                Create an account
              </Link>
            </div>
          </div>
        )}

        {previewQuery.isSuccess && games.length === 0 && (
          <div className="px-4 py-8 text-center">
            <p className="text-[12px] font-medium text-ink">
              No games on the board today.
            </p>
            <p className="mt-1 text-[12px] leading-4 text-muted">
              The next slate appears here as soon as it is priced.
            </p>
          </div>
        )}

        {games.map((game) => {
          const homeFavored = game.home_win_prob >= 0.5;
          const favorite = homeFavored ? game.home_team : game.away_team;
          const underdog = homeFavored ? game.away_team : game.home_team;
          const prob = homeFavored
            ? game.home_win_prob
            : 1 - game.home_win_prob;
          return (
            <div
              key={game.game_id}
              className="flex items-center gap-3 px-4 py-3.5"
            >
              <div className="flex -space-x-1.5">
                <TeamBadge abbr={game.away_team} size="md" />
                <TeamBadge abbr={game.home_team} size="md" />
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[12px] font-semibold text-ink">
                  {game.away_team} <span className="text-muted">at</span>{" "}
                  {game.home_team}
                </p>
                <p className="mt-0.5 text-[11px] text-muted">
                  Model favors{" "}
                  <span className="font-semibold text-ink">{favorite}</span>{" "}
                  over {underdog}
                </p>
              </div>
              <div className="text-right">
                <p className="stat-value text-[20px] text-ink">
                  {(prob * 100).toFixed(1)}%
                </p>
                <p className="text-[11px] text-muted">win probability</p>
              </div>
            </div>
          );
        })}
      </div>

      <div className="flex items-center justify-between gap-2 border-t border-line bg-surface-muted/40 px-4 py-2.5">
        <p className="text-[11px] leading-4 text-muted">
          A free look at today&apos;s board. The full slate adds props,
          parlays, and every upcoming date.
        </p>
        <Link
          href="/signup"
          className="shrink-0 text-[11px] font-semibold text-link"
        >
          Unlock all
        </Link>
      </div>
    </div>
  );
}
