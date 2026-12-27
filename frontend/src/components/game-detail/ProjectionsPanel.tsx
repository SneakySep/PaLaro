"use client";

import { Fragment, useMemo, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ApiError, getPlayerRecent, getProps } from "@/lib/api";
import type { Game, PlayerProps, PlayerSuggestion } from "@/lib/types";
import { formatPercent } from "@/lib/parlay";
import { useAuth } from "../auth/AuthProvider";
import { TeamBadge } from "../ui/TeamBadge";
import { formatCount, formatEv, formatMinutes, formatProjection } from "./formatters";
import { ErrorPanel, PanelSkeleton, StatCell } from "./primitives";

export function ModelLeans({ suggestions }: { suggestions: PlayerSuggestion[] }) {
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

export function ProjectionsPanel({ game }: { game: Game }) {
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
