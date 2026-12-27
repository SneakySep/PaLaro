"use client";

import { Fragment, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";
import { useQuery } from "@tanstack/react-query";
import { ApiError, getGameDetail, getPlayerRecent, getProps } from "@/lib/api";
import type {
  Game,
  GameBoxPlayer,
  GameDetail,
  GameMarkets,
  MarketGroup,
  MarketSide,
  PlayerProps,
  PlayerSuggestion,
  TeamSuggestion,
} from "@/lib/types";
import { formatPercent } from "@/lib/parlay";
import { teamColor } from "@/lib/teamColors";
import { useDialog } from "@/lib/useDialog";
import { useAuth } from "./auth/AuthProvider";
import { TeamBadge } from "./ui/TeamBadge";

interface GameDetailDrawerProps {
  game: Game | null;
  onClose: () => void;
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-3.5 py-2.5 text-[12px]">
      <span className="text-muted">{label}</span>
      <span className="text-right font-medium tabular-nums text-ink">
        {value}
      </span>
    </div>
  );
}

function formatStatus(status: string): string {
  if (status === "final") return "Final";
  if (status === "scheduled") return "Scheduled";
  return status.charAt(0).toUpperCase() + status.slice(1);
}

function formatMinutes(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

function formatCount(value: number | null): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return String(Math.round(value));
}

function formatProjection(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return value.toFixed(1);
}

function formatShooting(made: number | null, attempted: number | null): string {
  if (made == null && attempted == null) return "—";
  return `${made ?? 0}-${attempted ?? 0}`;
}

function PanelSkeleton({ label }: { label: string }) {
  return (
    <div aria-busy="true" aria-label={label} className="flex flex-col gap-2">
      <div className="skeleton h-3 w-28 rounded" />
      <div className="skeleton h-9 w-full rounded-md" />
      <div className="skeleton h-9 w-full rounded-md" />
      <div className="skeleton h-9 w-full rounded-md" />
    </div>
  );
}

function ErrorPanel({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rounded-lg border border-line bg-surface-muted/40 px-4 py-3.5">
      <p className="text-[12px] font-semibold text-ink">{title}</p>
      <p className="mt-1 text-[11.5px] leading-relaxed text-muted">{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn mt-3">
          Try again
        </button>
      )}
    </div>
  );
}

function StatCell({
  value,
  strong = false,
}: {
  value: string;
  strong?: boolean;
}) {
  return (
    <td
      className={`px-2 py-2 text-right tabular-nums ${
        strong ? "font-semibold text-ink" : "text-muted"
      }`}
    >
      {value}
    </td>
  );
}

function BoxScoreTable({ players }: { players: GameBoxPlayer[] }) {
  const [expanded, setExpanded] = useState<number | null>(null);
  const [showDnp, setShowDnp] = useState(false);

  const played = useMemo(
    () => players.filter((player) => player.did_play),
    [players]
  );
  const dnp = useMemo(
    () => players.filter((player) => !player.did_play),
    [players]
  );
  const rows = showDnp ? players : played;

  const totals = useMemo(
    () =>
      played.reduce(
        (sum, player) => ({
          minutes: sum.minutes + (player.minutes ?? 0),
          points: sum.points + (player.points ?? 0),
          rebounds: sum.rebounds + (player.rebounds ?? 0),
          assists: sum.assists + (player.assists ?? 0),
          threes: sum.threes + (player.fg3_made ?? 0),
        }),
        { minutes: 0, points: 0, rebounds: 0, assists: 0, threes: 0 }
      ),
    [played]
  );

  if (players.length === 0) {
    return (
      <p className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-4 py-5 text-center text-[11.5px] text-muted">
        No player lines were recorded for this team.
      </p>
    );
  }

  return (
    <div>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[460px] border-collapse text-[11.5px]">
          <thead>
            <tr className="border-b border-line bg-surface-muted/40 text-[11px] uppercase tracking-[0.12em] text-muted">
              <th scope="col" className="px-2.5 py-2 text-left font-bold">
                Player
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Min
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Pts
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Reb
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                Ast
              </th>
              <th scope="col" className="px-2 py-2 text-right font-bold">
                3PM
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((player) => {
              const isOpen = expanded === player.player_id;
              return (
                <Fragment key={player.player_id}>
                  <tr
                    className={`transition-colors ${
                      player.did_play
                        ? "hover:bg-surface-muted/40"
                        : "opacity-60"
                    }`}
                  >
                    <td className="px-2.5 py-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          setExpanded(isOpen ? null : player.player_id)
                        }
                        aria-expanded={isOpen}
                        aria-controls={`box-detail-${player.player_id}`}
                        className="flex w-full min-w-0 items-center gap-1.5 text-left font-medium text-ink"
                      >
                        <span className="truncate">{player.name}</span>
                        {!player.did_play && (
                          <span className="shrink-0 rounded border border-line px-1 py-px text-[11px] font-bold uppercase tracking-[0.08em] text-muted">
                            DNP
                          </span>
                        )}
                        <svg
                          width="9"
                          height="9"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2.4"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          aria-hidden="true"
                          className={`ml-auto shrink-0 text-muted transition-transform ${
                            isOpen ? "rotate-180" : ""
                          }`}
                        >
                          <path d="M6 9l6 6 6-6" />
                        </svg>
                      </button>
                    </td>
                    <StatCell value={formatMinutes(player.minutes)} />
                    <StatCell value={formatCount(player.points)} strong />
                    <StatCell value={formatCount(player.rebounds)} />
                    <StatCell value={formatCount(player.assists)} />
                    <StatCell value={formatCount(player.fg3_made)} />
                  </tr>
                  {isOpen && (
                    <tr id={`box-detail-${player.player_id}`}>
                      <td
                        colSpan={6}
                        className="bg-surface-muted/30 px-2.5 py-2.5"
                      >
                        <dl className="grid grid-cols-3 gap-x-4 gap-y-2 text-[12px] sm:grid-cols-6">
                          {[
                            {
                              label: "FG",
                              value: formatShooting(
                                player.fg_made,
                                player.fg_att
                              ),
                            },
                            {
                              label: "3P",
                              value: formatShooting(
                                player.fg3_made,
                                player.fg3_att
                              ),
                            },
                            {
                              label: "FT",
                              value: formatShooting(
                                player.ft_made,
                                player.ft_att
                              ),
                            },
                            {
                              label: "STL",
                              value: formatCount(player.steals),
                            },
                            {
                              label: "BLK",
                              value: formatCount(player.blocks),
                            },
                            {
                              label: "TO",
                              value: formatCount(player.turnovers),
                            },
                            {
                              label: "PF",
                              value: formatCount(player.personal_fouls),
                            },
                            {
                              label: "PRA",
                              value: formatCount(player.pra),
                            },
                          ].map((item) => (
                            <div key={item.label}>
                              <dt className="text-[11px] font-bold uppercase tracking-[0.1em] text-muted">
                                {item.label}
                              </dt>
                              <dd className="mt-0.5 font-medium tabular-nums text-ink">
                                {item.value}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
          {played.length > 0 && (
            <tfoot>
              <tr className="border-t border-line bg-surface-muted/40 text-[11px]">
                <th
                  scope="row"
                  className="px-2.5 py-2 text-left font-bold uppercase tracking-[0.1em] text-muted"
                >
                  Team totals
                </th>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {formatMinutes(totals.minutes)}
                </td>
                <td className="px-2 py-2 text-right font-semibold tabular-nums text-ink">
                  {totals.points}
                </td>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {totals.rebounds}
                </td>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {totals.assists}
                </td>
                <td className="px-2 py-2 text-right tabular-nums text-muted">
                  {totals.threes}
                </td>
              </tr>
            </tfoot>
          )}
        </table>
      </div>

      {dnp.length > 0 && (
        <button
          type="button"
          onClick={() => setShowDnp((current) => !current)}
          aria-pressed={showDnp}
          className="mt-2 text-[12px] font-semibold text-link transition-colors hover:text-ink"
        >
          {showDnp
            ? "Hide players who did not play"
            : `Show ${dnp.length} player${dnp.length === 1 ? "" : "s"} who did not play`}
        </button>
      )}
    </div>
  );
}

function BoxScorePanel({ detail }: { detail: GameDetail }) {
  const box = detail.box_score;
  const [side, setSide] = useState<"away" | "home">(() =>
    box && box.away.length === 0 && box.home.length > 0 ? "home" : "away"
  );
  const panelId = useId();
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  if (!box) {
    return (
      <p className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-4 py-5 text-center text-[11.5px] leading-relaxed text-muted">
        The box score for this game has not been synced yet. Final player lines
        usually appear within a few hours of the game ending.
      </p>
    );
  }

  const players = side === "home" ? box.home : box.away;
  const options = [
    { key: "away" as const, abbr: detail.away_team },
    { key: "home" as const, abbr: detail.home_team },
  ];

  return (
    <div>
      <div
        role="tablist"
        aria-label="Box score team"
        className="mb-2.5 inline-flex rounded-lg border border-line bg-surface p-0.5"
      >
        {options.map((option, index) => {
          const active = side === option.key;
          const onKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
            let next = index;
            if (event.key === "ArrowRight") {
              next = (index + 1) % options.length;
            } else if (event.key === "ArrowLeft") {
              next = (index - 1 + options.length) % options.length;
            } else if (event.key === "Home") {
              next = 0;
            } else if (event.key === "End") {
              next = options.length - 1;
            } else {
              return;
            }
            event.preventDefault();
            setSide(options[next].key);
            tabRefs.current[next]?.focus();
          };
          return (
            <button
              key={option.key}
              ref={(element) => {
                tabRefs.current[index] = element;
              }}
              type="button"
              role="tab"
              id={`${panelId}-${option.key}-tab`}
              aria-selected={active}
              aria-controls={`${panelId}-panel`}
              tabIndex={active ? 0 : -1}
              onClick={() => setSide(option.key)}
              onKeyDown={onKeyDown}
              className={`tap flex min-h-10 items-center gap-1.5 rounded-md px-3 py-2 text-[11.5px] font-bold uppercase tracking-[0.08em] transition-colors ${
                active
                  ? "bg-league text-league-ink"
                  : "text-muted hover:text-ink"
              }`}
            >
              <TeamBadge abbr={option.abbr} size="xs" />
              {option.abbr}
            </button>
          );
        })}
      </div>
      <div
        id={`${panelId}-panel`}
        role="tabpanel"
        aria-labelledby={`${panelId}-${side}-tab`}
      >
        <BoxScoreTable
          key={`${detail.game_id}-${side}`}
          players={players}
        />
      </div>
    </div>
  );
}

function ModelLeans({ suggestions }: { suggestions: PlayerSuggestion[] }) {
  if (suggestions.length === 0) return null;
  const hasValue = suggestions.some((item) => item.kind === "value");
  return (
    <div className="mb-3">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h4 className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
          Model leans
        </h4>
        <span className="text-[11px] text-muted">
          {hasValue ? "Top 3 by model edge" : "Top projected players"}
        </span>
      </div>
      <div className="flex flex-col gap-2">
        {suggestions.map((suggestion) => (
          <div
            key={`${suggestion.player_id}-${suggestion.stat}-${suggestion.direction}`}
            className="rounded-lg border border-line bg-surface-muted/25 px-3 py-2.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[12px] font-semibold text-ink">
                {suggestion.name}
                <span className="ml-1.5 font-normal text-muted">
                  {suggestion.team} · {suggestion.label}{" "}
                  {suggestion.direction}
                  {suggestion.line != null
                    ? ` ${suggestion.line.toFixed(1)}`
                    : ""}
                </span>
              </p>
              {suggestion.kind === "value" ? (
                <span className="rounded-full border border-court/30 bg-court-soft px-2 py-0.5 text-[11px] font-bold text-court">
                  {formatEv(suggestion.ev)}
                </span>
              ) : (
                <span className="rounded-full border border-line bg-surface px-2 py-0.5 text-[11px] font-bold text-muted">
                  Projection {suggestion.projection.toFixed(1)}
                </span>
              )}
            </div>
            <p className="mt-0.5 text-[12px] leading-relaxed text-muted">
              {suggestion.reason}
              {suggestion.bookmaker && suggestion.book_price != null
                ? ` · ${suggestion.bookmaker} ${suggestion.book_price.toFixed(2)}`
                : ""}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}

function PlayerRecentForm({
  playerId,
  season,
  before,
}: {
  playerId: number;
  season: number;
  before: string;
}) {
  const query = useQuery({
    queryKey: ["player-recent", playerId, season, before],
    queryFn: () => getPlayerRecent(playerId, season, before),
    enabled: season > 0,
    retry: false,
    staleTime: 5 * 60_000,
  });

  if (season <= 0) {
    return <p className="text-[12px] text-muted">Recent form unavailable.</p>;
  }
  if (query.isLoading) {
    return <p className="text-[12px] text-muted">Loading recent form…</p>;
  }
  if (query.isError) {
    return (
      <p className="text-[12px] text-muted">
        Recent form could not be loaded.
      </p>
    );
  }
  const games = query.data ?? [];
  if (games.length === 0) {
    return <p className="text-[12px] text-muted">No recent games found.</p>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[420px] border-collapse text-[12px]">
        <thead>
          <tr className="text-[11px] uppercase tracking-[0.1em] text-muted">
            <th scope="col" className="px-1 py-1 text-left font-bold">
              Date
            </th>
            <th scope="col" className="px-1 py-1 text-left font-bold">
              Opp
            </th>
            <th scope="col" className="px-1 py-1 text-right font-bold">
              Min
            </th>
            <th scope="col" className="px-1 py-1 text-right font-bold">
              Pts
            </th>
            <th scope="col" className="px-1 py-1 text-right font-bold">
              Reb
            </th>
            <th scope="col" className="px-1 py-1 text-right font-bold">
              Ast
            </th>
            <th scope="col" className="px-1 py-1 text-right font-bold">
              3PM
            </th>
            <th scope="col" className="px-1 py-1 text-right font-bold">
              PRA
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line/70">
          {games.map((game) => (
            <tr key={`${game.game_id}-${game.date}`}>
              <td className="px-1 py-1 text-muted">{game.date.slice(5)}</td>
              <td className="px-1 py-1 text-ink">
                {game.is_home ? "vs" : "@"} {game.opponent}
              </td>
              <td className="px-1 py-1 text-right tabular-nums text-muted">
                {formatMinutes(game.minutes)}
              </td>
              <td className="px-1 py-1 text-right tabular-nums font-semibold text-ink">
                {formatCount(game.points)}
              </td>
              <td className="px-1 py-1 text-right tabular-nums text-muted">
                {formatCount(game.rebounds)}
              </td>
              <td className="px-1 py-1 text-right tabular-nums text-muted">
                {formatCount(game.assists)}
              </td>
              <td className="px-1 py-1 text-right tabular-nums text-muted">
                {formatCount(game.fg3_made)}
              </td>
              <td className="px-1 py-1 text-right tabular-nums text-muted">
                {formatCount(game.pra)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ProjectionTeam({
  abbr,
  name,
  players,
  season,
  before,
}: {
  abbr: string;
  name: string;
  players: PlayerProps[];
  season: number;
  before: string;
}) {
  const rows = useMemo(
    () =>
      [...players].sort(
        (a, b) => b.projected_minutes - a.projected_minutes
      ),
    [players]
  );
  const [expanded, setExpanded] = useState<number | null>(null);

  if (rows.length === 0) {
    return (
      <p className="px-3.5 py-3 text-[11px] text-muted">
        No projections for this team yet.
      </p>
    );
  }

  return (
    <div>
      <div className="flex items-center gap-2 border-b border-line bg-surface-muted/35 px-3.5 py-2">
        <TeamBadge abbr={abbr} size="xs" />
        <span className="font-display text-[12px] font-extrabold uppercase tracking-[0.06em] text-ink">
          {abbr}
        </span>
        <span className="truncate text-[11px] text-muted">{name}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[500px] border-collapse text-[11.5px]">
          <thead>
            <tr className="border-b border-line text-[11px] uppercase tracking-[0.12em] text-muted">
              <th scope="col" className="px-3 py-1.5 text-left font-bold">
                Player
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-bold">
                Min
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-bold">
                Pts
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-bold">
                Reb
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-bold">
                Ast
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-bold">
                3PM
              </th>
              <th scope="col" className="px-3 py-1.5 text-right font-bold">
                Play
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((player) => {
              const probable = player.play_probability >= 0.9;
              const isOpen = expanded === player.player_id;
              return (
                <Fragment key={player.player_id}>
                  <tr className="hover:bg-surface-muted/30">
                    <td className="max-w-[190px] px-3 py-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          setExpanded(isOpen ? null : player.player_id)
                        }
                        aria-expanded={isOpen}
                        className="flex w-full min-w-0 items-center gap-1.5 text-left font-medium text-ink"
                      >
                        <span className="truncate">{player.name}</span>
                        <svg
                          width="9"
                          height="9"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2.4"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          aria-hidden="true"
                          className={`ml-auto shrink-0 text-muted transition-transform ${
                            isOpen ? "rotate-180" : ""
                          }`}
                        >
                          <path d="M6 9l6 6 6-6" />
                        </svg>
                      </button>
                    </td>
                    <StatCell
                      value={formatProjection(player.projected_minutes)}
                    />
                    <StatCell
                      value={formatProjection(
                        player.markets.points?.projection
                      )}
                      strong
                    />
                    <StatCell
                      value={formatProjection(
                        player.markets.rebounds?.projection
                      )}
                    />
                    <StatCell
                      value={formatProjection(
                        player.markets.assists?.projection
                      )}
                    />
                    <StatCell
                      value={formatProjection(
                        player.markets.fg3_made?.projection
                      )}
                    />
                    <td className="px-3 py-1.5 text-right">
                      <span
                        className={`inline-flex rounded-full border px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-[0.06em] ${
                          probable
                            ? "border-court/30 bg-court-soft text-court"
                            : "border-line bg-surface-muted/60 text-muted"
                        }`}
                      >
                        {probable
                          ? "Probable"
                          : `${formatPercent(player.play_probability, 0)} play`}
                      </span>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr>
                      <td
                        colSpan={7}
                        className="bg-surface-muted/30 px-3 py-2.5"
                      >
                        <PlayerRecentForm
                          playerId={player.player_id}
                          season={season}
                          before={before}
                        />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ProjectionsPanel({ game }: { game: Game }) {
  const { user } = useAuth();
  const propsEnabled = Boolean(user?.plan.features.props);

  const propsQuery = useQuery({
    queryKey: ["game-props", game.game_id, game.date],
    queryFn: () => getProps(game.date, game.game_id),
    enabled: propsEnabled,
    retry: false,
    staleTime: 60_000,
  });

  if (!propsEnabled) {
    return (
      <div className="rounded-lg border border-court/20 bg-court-soft px-4 py-3.5">
        <p className="text-[12px] font-semibold text-ink">
          Player projections require a props plan
        </p>
        <p className="mt-1 text-[11.5px] leading-relaxed text-court">
          Starter and above include projected minutes, points, rebounds,
          assists, and threes for every scheduled game.
        </p>
        <Link href="/pricing" className="btn btn-primary mt-3">
          Compare plans
        </Link>
      </div>
    );
  }

  if (propsQuery.isLoading) {
    return <PanelSkeleton label="Loading player projections" />;
  }

  if (propsQuery.isError) {
    const error = propsQuery.error;
    const message =
      error instanceof ApiError
        ? error.message
        : "Could not load player projections for this game.";
    return (
      <ErrorPanel
        title="Projections unavailable"
        message={message}
        onRetry={() => propsQuery.refetch()}
      />
    );
  }

  const gameProps =
    propsQuery.data?.games.find((entry) => entry.game_id === game.game_id) ??
    propsQuery.data?.games[0] ??
    null;

  if (!gameProps || gameProps.players.length === 0) {
    return (
      <p className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-4 py-5 text-center text-[11.5px] leading-relaxed text-muted">
        Projections for this game are not available yet. The model publishes
        them once the slate is within range and player availability is known.
      </p>
    );
  }

  const away = gameProps.players.filter((player) => !player.is_home);
  const home = gameProps.players.filter((player) => player.is_home);

  return (
    <div>
      <ModelLeans suggestions={gameProps.suggestions ?? []} />
      <div className="overflow-hidden rounded-lg border border-line">
        <ProjectionTeam
          abbr={gameProps.away_team}
          name={gameProps.away_name}
          players={away}
          season={game.season ?? 0}
          before={game.date}
        />
        <ProjectionTeam
          abbr={gameProps.home_team}
          name={gameProps.home_name}
          players={home}
          season={game.season ?? 0}
          before={game.date}
        />
      </div>
      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
        <p className="text-[11px] text-muted">
          Model projections, not book lines. Play is the modeled chance the
          player appears.
        </p>
        <Link
          href={`/dashboard?tab=props&date=${game.date}&game=${game.game_id}`}
          className="text-link shrink-0 text-[12px] font-semibold"
        >
          Open full props board
        </Link>
      </div>
    </div>
  );
}

function formatMarketLine(value: number | null, signed = true): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const rounded = Math.abs(value) < 0.05 ? 0 : value;
  return `${signed && rounded > 0 ? "+" : ""}${rounded.toFixed(1)}`;
}

function formatEv(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value >= 0 ? "+" : ""}${(value * 100).toFixed(1)}%`;
}

function ModelSideCell({
  side,
  market,
}: {
  side: MarketSide;
  market: string;
}) {
  if (market === "moneyline") {
    return (
      <span className="tabular-nums">
        {side.model_probability != null
          ? formatPercent(side.model_probability, 1)
          : "—"}
        {side.fair_decimal != null && (
          <span className="ml-1 text-muted">
            {side.fair_decimal.toFixed(2)}
          </span>
        )}
      </span>
    );
  }
  return (
    <span className="tabular-nums">
      {formatMarketLine(side.model_line, market !== "total")}
      {side.model_probability != null && (
        <span className="ml-1 text-muted">
          {formatPercent(side.model_probability, 0)}
        </span>
      )}
    </span>
  );
}

function MarketTable({
  group,
  books,
}: {
  group: MarketGroup;
  books: string[];
}) {
  const bestKey = (side: MarketSide) =>
    side.best ? `${side.best.sportsbook}|${side.best.price}` : null;

  return (
    <div className="overflow-hidden rounded-lg border border-line">
      <div className="flex items-center justify-between gap-2 border-b border-line bg-surface-muted/35 px-3 py-2">
        <span className="font-display text-[11px] font-extrabold uppercase tracking-[0.08em] text-ink">
          {group.label}
        </span>
        {group.model_line != null && group.market !== "moneyline" && (
          <span className="text-[11px] text-muted">
            Model {formatMarketLine(group.model_line, group.market === "spread")}
          </span>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] border-collapse text-[11px]">
          <thead>
            <tr className="border-b border-line text-[11px] uppercase tracking-[0.1em] text-muted">
              <th scope="col" className="px-3 py-1.5 text-left font-bold">
                Side
              </th>
              <th scope="col" className="px-2 py-1.5 text-left font-bold">
                Model
              </th>
              {books.map((book) => (
                <th
                  key={book}
                  scope="col"
                  className="px-2 py-1.5 text-right font-bold"
                >
                  {book}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {group.sides.map((side) => (
              <tr key={`${group.market}-${side.side}`}>
                <td className="px-3 py-1.5 font-medium text-ink">
                  {side.label}
                </td>
                <td className="px-2 py-1.5 text-muted">
                  <ModelSideCell side={side} market={group.market} />
                </td>
                {books.map((book) => {
                  const quote = side.quotes.find(
                    (item) => item.sportsbook === book
                  );
                  if (!quote) {
                    return (
                      <td
                        key={book}
                        className="px-2 py-1.5 text-right text-muted"
                      >
                        —
                      </td>
                    );
                  }
                  const isBest = bestKey(side) === `${book}|${quote.price}`;
                  const isValue = isBest && quote.ev > 0;
                  return (
                    <td
                      key={book}
                      className={`px-2 py-1.5 text-right tabular-nums ${
                        isValue
                          ? "bg-court-soft/60 font-semibold text-court"
                          : "text-ink"
                      }`}
                    >
                      {quote.line != null && (
                        <span className="mr-1 text-muted">
                          {formatMarketLine(quote.line, group.market !== "total")}
                        </span>
                      )}
                      {quote.price.toFixed(2)}
                      <span className="ml-1 text-[11px] text-muted">
                        {formatEv(quote.ev)}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function TeamLeans({ suggestions }: { suggestions: TeamSuggestion[] }) {
  return (
    <div className="mb-3">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h4 className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
          Team leans
        </h4>
        <span className="text-[11px] text-muted">Top 2 by model edge</span>
      </div>
      {suggestions.length === 0 ? (
        <p className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-3 py-2.5 text-[12px] leading-relaxed text-muted">
          No positive-EV team leans right now. The full market table is below.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          {suggestions.map((suggestion) => (
          <div
            key={`${suggestion.market}-${suggestion.side}`}
            className="rounded-lg border border-line bg-surface-muted/25 px-3 py-2.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[12px] font-semibold text-ink">
                {suggestion.side_label}
                <span className="ml-1.5 font-normal text-muted">
                  {suggestion.label}
                  {suggestion.line != null
                    ? ` ${formatMarketLine(
                        suggestion.line,
                        suggestion.market !== "total"
                      )}`
                    : ""}
                </span>
              </p>
              <span className="rounded-full border border-court/30 bg-court-soft px-2 py-0.5 text-[11px] font-bold text-court">
                {formatEv(suggestion.ev)}
              </span>
            </div>
            <p className="mt-0.5 text-[12px] leading-relaxed text-muted">
              {suggestion.reason}
              {suggestion.bookmaker && suggestion.book_price != null
                ? ` · ${suggestion.bookmaker} ${suggestion.book_price.toFixed(2)}`
                : ""}
            </p>
          </div>
          ))}
        </div>
      )}
    </div>
  );
}

function MarketLinesPanel({ markets }: { markets: GameMarkets }) {
  const books = useMemo(() => {
    const seen: string[] = [];
    for (const group of markets.groups) {
      for (const side of group.sides) {
        for (const quote of side.quotes) {
          if (!seen.includes(quote.sportsbook)) {
            seen.push(quote.sportsbook);
          }
        }
      }
    }
    return seen.slice(0, 4);
  }, [markets]);

  return (
    <div className="flex flex-col gap-2.5">
      <TeamLeans suggestions={markets.team_suggestions ?? []} />
      {markets.groups.map((group) => (
        <MarketTable key={group.market} group={group} books={books} />
      ))}
      <p className="text-[11px] leading-relaxed text-muted">
        Model projections and market comparisons are informational, not betting
        advice. Lines may be delayed and no outcome is guaranteed. PaLaro does
        not accept wagers.
      </p>
    </div>
  );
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
