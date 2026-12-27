"use client";

import { AnimatePresence, motion } from "framer-motion";
import { useQuery } from "@tanstack/react-query";
import { ApiError, getGameDetail } from "@/lib/api";
import type { Game } from "@/lib/types";
import { teamColor } from "@/lib/teamColors";
import { useDialog } from "@/lib/useDialog";
import { TeamBadge } from "./ui/TeamBadge";
import { BoxScorePanel } from "./game-detail/BoxScorePanel";
import { MarketLinesPanel } from "./game-detail/MarketLinesPanel";
import { ProjectionsPanel } from "./game-detail/ProjectionsPanel";
import { ErrorPanel, PanelSkeleton, Row } from "./game-detail/primitives";
import { formatStatus } from "./game-detail/formatters";

interface GameDetailDrawerProps {
  game: Game | null;
  onClose: () => void;
}

/**
 * Slide-over with a single game's detail.
 *
 * It is a true modal: Escape and the backdrop close it, focus is trapped
 * inside, and the page behind cannot scroll while it is open.
 */
export function GameDetailDrawer({ game, onClose }: GameDetailDrawerProps) {
  const dialogRef = useDialog<HTMLElement>(Boolean(game), onClose);

  const detailQuery = useQuery({
    queryKey: ["game-detail", game?.game_id],
    queryFn: () => getGameDetail(game!.game_id),
    enabled: Boolean(game),
    retry: false,
    // Finals are immutable, but keep a short window so a late box-score sync
    // shows up without a full page reload.
    staleTime: game?.status === "final" ? 5 * 60_000 : 60_000,
  });

  const home = game ? teamColor(game.home_team) : null;
  const away = game ? teamColor(game.away_team) : null;
  const hasScore = game?.home_points != null && game?.away_points != null;
  const homeWon = hasScore && game!.home_points! > game!.away_points!;
  const awayWon = hasScore && game!.away_points! > game!.home_points!;
  const detail = detailQuery.data;
  const homeName = detail?.home_name ?? home?.name ?? game?.home_team ?? "";
  const awayName = detail?.away_name ?? away?.name ?? game?.away_team ?? "";

  return (
    <AnimatePresence>
      {game && home && away && (
        <>
          <motion.div
            data-dialog-backdrop
            className="fixed inset-0 z-40 cursor-pointer bg-black/35 backdrop-blur-[3px]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            aria-hidden="true"
          />
          <motion.aside
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="game-detail-title"
            tabIndex={-1}
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-2xl flex-col overflow-y-auto border-l border-line bg-surface shadow-[-24px_0_70px_-40px_rgb(0_0_0/0.55)] outline-none sm:rounded-l-xl"
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", damping: 32, stiffness: 340 }}
          >
            <div
              className="h-1 w-full shrink-0"
              style={{
                background: `linear-gradient(to right, ${away.primary} 0%, ${away.primary} 50%, ${home.primary} 50%, ${home.primary} 100%)`,
              }}
              aria-hidden="true"
            />

            <div className="flex items-start justify-between gap-4 px-5 pb-4 pt-4">
              <div className="min-w-0">
                <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
                  {new Date(`${game.date}T12:00:00Z`).toLocaleDateString("en-US", {
                    weekday: "long",
                    month: "long",
                    day: "numeric",
                    year: "numeric",
                  })}
                </p>
                <h2
                  id="game-detail-title"
                  className="mt-1.5 font-display text-[26px] font-extrabold leading-[1.02] tracking-[-0.01em] text-ink"
                >
                  {awayName} at {homeName}
                </h2>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close"
                className="tap-square inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border border-line bg-surface text-muted transition-colors hover:border-line-strong hover:bg-surface-muted hover:text-ink"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <path d="M18 6L6 18M6 6l12 12" />
                </svg>
              </button>
            </div>

            <div className="px-5 pb-5">
              <div className="relative overflow-hidden rounded-lg bg-league p-4 text-league-ink">
                <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3">
                  <div className="flex min-w-0 flex-col items-center gap-2 text-center">
                    <TeamBadge abbr={game.away_team} size="lg" />
                    <span className="font-display text-[20px] font-extrabold leading-none tracking-[0.01em]">
                      {game.away_team}
                    </span>
                    <span className="w-full truncate text-[12px] text-league-muted">
                      {awayName}
                    </span>
                    {hasScore && (
                      <span
                        className={`stat-value text-[38px] ${
                          awayWon ? "text-league-ink" : "text-league-muted"
                        }`}
                      >
                        {game.away_points}
                      </span>
                    )}
                  </div>
                  <span className="font-display text-[11px] font-bold uppercase tracking-[0.16em] text-league-muted">
                    at
                  </span>
                  <div className="flex min-w-0 flex-col items-center gap-2 text-center">
                    <TeamBadge abbr={game.home_team} size="lg" />
                    <span className="font-display text-[20px] font-extrabold leading-none tracking-[0.01em]">
                      {game.home_team}
                    </span>
                    <span className="w-full truncate text-[12px] text-league-muted">
                      {homeName}
                    </span>
                    {hasScore && (
                      <span
                        className={`stat-value text-[38px] ${
                          homeWon ? "text-league-ink" : "text-league-muted"
                        }`}
                      >
                        {game.home_points}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            </div>

            <div className="px-5 pb-5">
              {game.status === "final" ? (
                <>
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <h3 className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
                      Box score
                    </h3>
                    {detail?.box_score && (
                      <span className="text-[11px] text-muted">
                        Tap a player for the full line
                      </span>
                    )}
                  </div>
                  {detailQuery.isLoading ? (
                    <PanelSkeleton label="Loading box score" />
                  ) : detailQuery.isError ? (
                    <ErrorPanel
                      title="Box score unavailable"
                      message={
                        detailQuery.error instanceof ApiError
                          ? detailQuery.error.message
                          : "Could not load this game's box score."
                      }
                      onRetry={() => detailQuery.refetch()}
                    />
                  ) : detail ? (
                    <BoxScorePanel key={detail.game_id} detail={detail} />
                  ) : null}
                </>
              ) : (
                <>
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <h3 className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
                      Projected player lines
                    </h3>
                    <span className="text-[11px] text-muted">
                      Scheduled game
                    </span>
                  </div>
                  <ProjectionsPanel key={game.game_id} game={game} />

                  <div className="mt-5">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <h3 className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
                        Market lines
                      </h3>
                      <span className="text-[11px] text-muted">
                        Model vs book
                      </span>
                    </div>
                    {detailQuery.isLoading ? (
                      <PanelSkeleton label="Loading market lines" />
                    ) : detail?.markets ? (
                      <MarketLinesPanel markets={detail.markets} />
                    ) : (
                      <p className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-4 py-4 text-center text-[11.5px] leading-relaxed text-muted">
                        Market lines are not available for this game yet. They
                        publish once the model and sportsbook feed cover the
                        slate.
                      </p>
                    )}
                  </div>
                </>
              )}
            </div>

            <div className="px-5 pb-8">
              <h3 className="mb-2 text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
                Game ledger
              </h3>
              <div className="divide-y divide-line rounded-lg border border-line bg-surface">
                <Row
                  label="Status"
                  value={
                    <span className="inline-flex items-center gap-1.5">
                      {!hasScore && game.status === "scheduled" && (
                        <span
                          className="h-1.5 w-1.5 rounded-full bg-court"
                          aria-hidden="true"
                        />
                      )}
                      {formatStatus(game.status)}
                    </span>
                  }
                />
                {hasScore ? (
                  <>
                    <Row
                      label="Margin"
                      value={`${Math.abs(game.home_points! - game.away_points!)} pts`}
                    />
                    <Row
                      label="Winner"
                      value={homeWon ? homeName : awayName}
                    />
                  </>
                ) : (
                  <Row label="Score" value="Not played yet" />
                )}
                {game.season != null && (
                  <Row
                    label="Season"
                    value={`${game.season}-${String(game.season + 1).slice(2)}`}
                  />
                )}
                <Row
                  label="Game ID"
                  value={
                    <span className="font-mono text-[11px] text-muted">
                      {game.game_id}
                    </span>
                  }
                />
              </div>

              <p className="mt-4 text-[11.5px] leading-relaxed text-muted">
                Upcoming predictions on the dashboard include a feature-level
                breakdown of trailing form, rest days, and shooting efficiency.
              </p>
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
