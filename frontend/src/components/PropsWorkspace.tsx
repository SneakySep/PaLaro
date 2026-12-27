"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ApiError, getPropDates, getProps } from "@/lib/api";
import type {
  GameProps,
  PlayerProps,
  PropDate,
  PropLeg,
  PropStat,
} from "@/lib/types";
import {
  MAX_PARLAY_LEGS,
  STAT_SHORT,
  formatPercent,
  formatSlateDate,
  legKey,
  parseLegsParam,
  serializeLegs,
} from "@/lib/parlay";
import { ParlaySlip } from "./ParlaySlip";
import { ParlayUpsell } from "./ParlayUpsell";
import { TeamBadge } from "./ui/TeamBadge";
import { useAuth } from "./auth/AuthProvider";

interface PropsWorkspaceProps {
  dateParam: string;
  gameParam: string;
  legsParam: string;
  includeAvailability: boolean;
  oddsParam: string;
  updateParams: (patch: Record<string, string | number | null>) => void;
}

function PropsSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading player props">
      <div className="panel p-2.5">
        <div className="skeleton mb-2 h-2.5 w-24 rounded" />
        <div className="flex gap-1.5 overflow-hidden">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="skeleton h-11 w-28 shrink-0 rounded-[9px]" />
          ))}
        </div>
      </div>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px] xl:items-start">
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex gap-1.5 overflow-hidden">
            {Array.from({ length: 5 }).map((_, index) => (
              <div key={index} className="skeleton h-8 w-24 shrink-0 rounded-full" />
            ))}
          </div>
          <div className="panel p-4">
            <div className="skeleton h-10 w-64 rounded" />
            <div className="mt-4 grid gap-2 sm:grid-cols-[minmax(0,1.1fr)_repeat(5,minmax(0,0.8fr))]">
              {Array.from({ length: 24 }).map((_, index) => (
                <div key={index} className="skeleton h-14 rounded-[9px]" />
              ))}
            </div>
          </div>
        </div>
        <div className="panel p-4">
          <div className="skeleton h-5 w-28 rounded" />
          <div className="skeleton mt-3 h-20 w-full rounded-[10px]" />
          <div className="skeleton mt-3 h-10 w-full rounded-[10px]" />
        </div>
      </div>
    </div>
  );
}

function DateRail({
  dates,
  activeDate,
  loading,
  onSelect,
}: {
  dates: PropDate[];
  activeDate: string;
  loading: boolean;
  onSelect: (date: string) => void;
}) {
  return (
    <div className="panel p-2.5">
      <div className="flex items-center justify-between gap-2 px-1 pb-2">
        <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
          Slate date · US Eastern
        </span>
        <span className="text-[11px] text-muted">
          {loading
            ? "Loading…"
            : `${dates.length} upcoming ${dates.length === 1 ? "date" : "dates"}`}
        </span>
      </div>
      <div className="no-scrollbar flex gap-1.5 overflow-x-auto pb-0.5">
        {dates.map((entry) => {
          const { weekday, monthDay } = formatSlateDate(entry.date);
          const active = entry.date === activeDate;
          return (
            <button
              key={entry.date}
              type="button"
              onClick={() => onSelect(entry.date)}
              aria-pressed={active}
              className={`tap relative flex shrink-0 flex-col items-start overflow-hidden rounded-md border px-3 py-1.5 text-left transition-colors ${
                active
                  ? "border-transparent bg-league text-league-ink"
                  : "border-line bg-surface text-ink hover:border-line-strong hover:bg-surface-muted/50"
              }`}
            >
              {active && (
                <span
                  className="absolute inset-x-0 top-0 h-[2px] bg-court"
                  aria-hidden="true"
                />
              )}
              <span className="flex items-baseline gap-1.5">
                <span className="font-display text-[13px] font-extrabold uppercase tracking-[0.05em]">
                  {weekday}
                </span>
                <span
                  className={`text-[11px] ${
                    active ? "text-league-muted" : "text-muted"
                  }`}
                >
                  {monthDay}
                </span>
              </span>
              <span
                className={`mt-0.5 text-[12px] tabular-nums ${
                  active ? "text-league-muted" : "text-muted"
                }`}
              >
                {entry.games} {entry.games === 1 ? "game" : "games"}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function GameRail({
  games,
  selectedId,
  onSelect,
}: {
  games: GameProps[];
  selectedId: string | null;
  onSelect: (gameId: string) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="mr-0.5 text-[12px] font-bold uppercase tracking-[0.12em] text-muted">
        Game
      </span>
      {games.map((game) => {
        const active = game.game_id === selectedId;
        return (
          <button
            key={game.game_id}
            type="button"
            onClick={() => onSelect(game.game_id)}
            aria-pressed={active}
            aria-label={`${game.away_name} at ${game.home_name}`}
            title={`${game.away_name} at ${game.home_name}`}
            className={`tap inline-flex min-h-9 shrink-0 items-center gap-1 rounded-md border px-2 text-[12px] font-semibold transition-colors ${
              active
                ? "border-transparent bg-court text-white dark:text-[#06101f]"
                : "border-line bg-surface text-muted hover:border-line-strong hover:text-ink"
            }`}
          >
            <TeamBadge abbr={game.away_team} size="xs" />
            <span>{game.away_team}</span>
            <span className={active ? "text-white/70 dark:text-[#06101f]/70" : "text-muted"}>@</span>
            <TeamBadge abbr={game.home_team} size="xs" />
            <span>{game.home_team}</span>
          </button>
        );
      })}
    </div>
  );
}

function MarketCell({
  player,
  stat,
  activeLeg,
  includeAvailability,
  limitReached,
  onToggle,
}: {
  player: PlayerProps;
  stat: PropStat;
  activeLeg: PropLeg | undefined;
  includeAvailability: boolean;
  limitReached: boolean;
  onToggle: (player: PlayerProps, stat: PropStat) => void;
}) {
  const market = player.markets[stat];
  const line = activeLeg?.line ?? market.line;
  const direction = activeLeg?.direction ?? "over";
  const lineInfo = market.lines.find(
    (option) => Math.abs(option.line - line) < 1e-9
  );
  const conditional =
    direction === "over"
      ? lineInfo?.over_probability ?? market.over_probability
      : lineInfo?.under_probability ?? market.under_probability;
  const probability = includeAvailability
    ? conditional * player.play_probability
    : conditional;
  const onBookLine =
    market.line_source === "book" &&
    market.book_line != null &&
    Math.abs(line - market.book_line) < 1e-9;
  const bookPrice = onBookLine
    ? direction === "over"
      ? market.book_over_price
      : market.book_under_price
    : null;
  const disabled = limitReached && !activeLeg;

  return (
    <button
      type="button"
      onClick={() => onToggle(player, stat)}
      disabled={disabled}
      aria-pressed={Boolean(activeLeg)}
      aria-label={`${player.name} ${market.label} ${direction} ${line}, ${formatPercent(probability, 0)}${bookPrice != null ? ` at ${market.bookmaker} ${bookPrice.toFixed(2)}` : ""}${includeAvailability ? " with DNP counted as a loss" : ""}`}
      title={`${market.label} projection ${market.projection.toFixed(1)} · ${direction} ${line} · ${formatPercent(probability, 1)}${bookPrice != null ? ` · ${market.bookmaker} ${bookPrice.toFixed(2)}` : ""}${disabled ? " · parlay is full" : ""}`}
      className={`tap flex min-h-[86px] w-[118px] shrink-0 flex-col justify-between rounded-md border px-2 py-2 text-left transition-colors sm:w-auto sm:shrink ${
        activeLeg
          ? "border-court bg-court-soft ring-1 ring-court/20"
          : "border-line bg-surface hover:border-line-strong hover:bg-surface-muted/50"
      } disabled:cursor-not-allowed disabled:opacity-35`}
    >
      <span className="flex items-center justify-between gap-1">
        <span className="text-[11px] font-bold uppercase tracking-[0.08em] text-muted">
          {STAT_SHORT[stat]}
        </span>
        <span className="flex items-center gap-1">
          {bookPrice != null && (
            <span className="text-[11px] font-semibold tabular-nums text-muted">
              {bookPrice.toFixed(2)}
            </span>
          )}
          {activeLeg && (
            <svg
              width="12"
              height="12"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="3"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="shrink-0 text-court"
              aria-hidden="true"
            >
              <path d="M20 6L9 17l-5-5" />
            </svg>
          )}
        </span>
      </span>
      <span className="whitespace-nowrap font-display text-[16px] font-extrabold leading-none text-ink xl:text-[18px]">
        {direction === "over" ? "Over" : "Under"} {line}
      </span>
      <span className="flex flex-wrap items-baseline justify-between gap-x-1 text-[11px] tabular-nums text-muted">
        <span className="whitespace-nowrap">
          Proj {market.projection.toFixed(1)}
        </span>
        <span className="whitespace-nowrap font-semibold text-ink">
          {formatPercent(probability, 0)}
        </span>
      </span>
    </button>
  );
}

function PlayerRow({
  player,
  activeLegs,
  includeAvailability,
  limitReached,
  onToggle,
}: {
  player: PlayerProps;
  activeLegs: Map<string, PropLeg>;
  includeAvailability: boolean;
  limitReached: boolean;
  onToggle: (player: PlayerProps, stat: PropStat) => void;
}) {
  return (
    <div className="grid gap-2 px-3 py-2.5 transition-colors hover:bg-surface-muted/25 sm:grid-cols-[minmax(0,1.1fr)_repeat(5,minmax(0,0.8fr))] sm:items-center sm:gap-1.5">
      <div className="min-w-0 sm:pr-2">
        <p className="truncate text-[12.5px] font-semibold leading-tight text-ink">
          {player.name}
        </p>
        <p className="mt-0.5 flex items-center gap-1.5 text-[11px] tabular-nums text-muted">
          <span>{player.projected_minutes.toFixed(1)} min</span>
          <span aria-hidden="true">·</span>
          <span>{formatPercent(player.play_probability, 0)} play</span>
        </p>
      </div>
      <div className="no-scrollbar -mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 sm:mx-0 sm:contents sm:gap-1.5 sm:overflow-visible sm:px-0 sm:pb-0">
        {(Object.keys(STAT_SHORT) as PropStat[]).map((stat) => (
          <MarketCell
            key={stat}
            player={player}
            stat={stat}
            activeLeg={activeLegs.get(legKey(player.player_id, stat))}
            includeAvailability={includeAvailability}
            limitReached={limitReached}
            onToggle={onToggle}
          />
        ))}
      </div>
    </div>
  );
}

function TeamBlock({
  abbr,
  name,
  players,
  activeLegs,
  includeAvailability,
  limitReached,
  onToggle,
}: {
  abbr: string;
  name: string;
  players: PlayerProps[];
  activeLegs: Map<string, PropLeg>;
  includeAvailability: boolean;
  limitReached: boolean;
  onToggle: (player: PlayerProps, stat: PropStat) => void;
}) {
  return (
    <section>
      <header className="flex items-center gap-2 border-b border-line bg-surface-muted/45 px-3.5 py-2">
        <TeamBadge abbr={abbr} size="sm" />
        <span className="font-display text-[14px] font-extrabold uppercase tracking-[0.06em] text-ink">
          {abbr}
        </span>
        <span className="truncate text-[12px] text-muted">{name}</span>
        <span className="ml-auto shrink-0 text-[12px] font-semibold uppercase tracking-[0.1em] text-muted">
          {players.length} {players.length === 1 ? "player" : "players"}
        </span>
      </header>
      {players.length === 0 ? (
        <p className="px-4 py-5 text-[11px] text-muted">
          No players with a projection on this team.
        </p>
      ) : (
        <div className="divide-y divide-line">
          {players.map((player) => (
            <PlayerRow
              key={player.player_id}
              player={player}
              activeLegs={activeLegs}
              includeAvailability={includeAvailability}
              limitReached={limitReached}
              onToggle={onToggle}
            />
          ))}
        </div>
      )}
    </section>
  );
}

function ProjectionBoard({
  game,
  slateDate,
  activeLegs,
  includeAvailability,
  limitReached,
  onToggle,
}: {
  game: GameProps;
  slateDate: string;
  activeLegs: Map<string, PropLeg>;
  includeAvailability: boolean;
  limitReached: boolean;
  onToggle: (player: PlayerProps, stat: PropStat) => void;
}) {
  const awayPlayers = game.players.filter((player) => !player.is_home);
  const homePlayers = game.players.filter((player) => player.is_home);
  const { weekday, monthDay } = formatSlateDate(slateDate);
  const bookmakers = [
    ...new Set(
      game.players.flatMap((player) =>
        Object.values(player.markets)
          .map((market) => market.bookmaker)
          .filter((book): book is string => Boolean(book))
      )
    ),
  ];

  return (
    <div className="panel overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-3.5 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <TeamBadge abbr={game.away_team} size="sm" />
            <span className="font-display text-[17px] font-extrabold leading-none tracking-[-0.01em] text-ink">
              {game.away_name}
            </span>
            <span className="font-display text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
              at
            </span>
            <TeamBadge abbr={game.home_team} size="sm" />
            <span className="font-display text-[17px] font-extrabold leading-none tracking-[-0.01em] text-ink">
              {game.home_name}
            </span>
          </div>
          <p className="mt-1.5 text-[11px] text-muted">
            {weekday}, {monthDay} · {game.players.length} projected players ·{" "}
            {includeAvailability
              ? "DNP counts as a loss"
              : "conditional on playing"}
            {bookmakers.length > 0
              ? ` · ${bookmakers.join(" / ")} lines`
              : ""}
          </p>
        </div>
      </div>

      <div className="flex flex-col divide-y divide-line">
        <TeamBlock
          abbr={game.away_team}
          name={game.away_name}
          players={awayPlayers}
          activeLegs={activeLegs}
          includeAvailability={includeAvailability}
          limitReached={limitReached}
          onToggle={onToggle}
        />
        <TeamBlock
          abbr={game.home_team}
          name={game.home_name}
          players={homePlayers}
          activeLegs={activeLegs}
          includeAvailability={includeAvailability}
          limitReached={limitReached}
          onToggle={onToggle}
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line bg-surface-muted/25 px-3.5 py-2">
        <p className="text-[12px] leading-4 text-muted">
          The line leads; the projection and model probability sit below it.
          Book price shows when the line matches the sportsbook.
        </p>
        <p className="text-[12px] text-muted">
          Tap a market to {limitReached ? "remove or replace" : "add"} a leg
        </p>
      </div>
    </div>
  );
}

/**
 * Player-prop board plus parlay slip for one slate.
 *
 * The selected date, game, legs, availability toggle, and book odds all live in
 * the page URL, so a board state can be shared or reloaded exactly.
 */
export function PropsWorkspace({
  dateParam,
  gameParam,
  legsParam,
  includeAvailability,
  oddsParam,
  updateParams,
}: PropsWorkspaceProps) {
  const { user } = useAuth();
  const features = user?.plan.features;
  const parlayEnabled = features?.parlay ?? false;
  // With no parlay, keep collecting legs so an upgrade can price the same slip.
  const maxLegs = parlayEnabled
    ? Math.max(1, features?.parlay_max_legs ?? MAX_PARLAY_LEGS)
    : MAX_PARLAY_LEGS;

  const datesQuery = useQuery({
    queryKey: ["prop-dates"],
    queryFn: getPropDates,
    staleTime: 60_000,
    // The backend syncs final scores and box scores every 10 minutes.
    refetchInterval: 5 * 60_000,
  });

  const slateQuery = useQuery({
    queryKey: ["props-slate", dateParam || "default"],
    queryFn: () => getProps(dateParam || undefined),
    retry: false,
    // Persisting the resolved default date into the URL changes the query key;
    // keep the loaded slate visible instead of flashing the skeleton.
    placeholderData: keepPreviousData,
    refetchInterval: 5 * 60_000,
  });

  const slate = slateQuery.data ?? null;
  const slateDate = slate?.date;

  // Persist the API's default date into the URL so reloads and shared links
  // always refer to the same slate.
  useEffect(() => {
    if (!dateParam && slateDate) {
      updateParams({ date: slateDate });
    }
  }, [dateParam, slateDate, updateParams]);

  const dates = useMemo<PropDate[]>(() => {
    const list = datesQuery.data?.dates ?? [];
    if (!slate || list.some((entry) => entry.date === slate.date)) return list;
    return [...list, { date: slate.date, games: slate.games.length }].sort(
      (a, b) => a.date.localeCompare(b.date)
    );
  }, [datesQuery.data, slate]);

  const games = useMemo(() => slate?.games ?? [], [slate]);
  const selectedGame = useMemo(
    () => games.find((game) => game.game_id === gameParam) ?? games[0] ?? null,
    [games, gameParam]
  );
  const totalPlayers = useMemo(
    () => games.reduce((sum, game) => sum + game.players.length, 0),
    [games]
  );

  const playersById = useMemo(() => {
    const map = new Map<number, PlayerProps>();
    for (const game of games) {
      for (const player of game.players) map.set(player.player_id, player);
    }
    return map;
  }, [games]);

  // Leg edits are kept locally so taps apply on the next frame, then mirrored
  // into the URL for sharing. The ref holds the newest set so two edits in the
  // same tick (e.g. tap Under, then change the line) compose instead of the
  // second one rebuilding from stale state.
  const [legs, setLegs] = useState<PropLeg[]>(() =>
    parseLegsParam(legsParam)
  );
  const legsRef = useRef<PropLeg[]>(legs);
  const [availability, setAvailability] = useState(includeAvailability);
  const [odds, setOdds] = useState(oddsParam);
  const [syncedUrl, setSyncedUrl] = useState({
    legsParam,
    includeAvailability,
    oddsParam,
  });

  // Keep local controls in step with browser back/forward or a pasted URL
  // while the props tab stays mounted. Adjusting during render avoids an
  // extra stale frame from an effect.
  if (
    syncedUrl.legsParam !== legsParam ||
    syncedUrl.includeAvailability !== includeAvailability ||
    syncedUrl.oddsParam !== oddsParam
  ) {
    const previous = syncedUrl;
    setSyncedUrl({ legsParam, includeAvailability, oddsParam });
    if (previous.legsParam !== legsParam) {
      setLegs(parseLegsParam(legsParam));
    }
    if (previous.includeAvailability !== includeAvailability) {
      setAvailability(includeAvailability);
    }
    if (previous.oddsParam !== oddsParam) {
      setOdds(oddsParam);
    }
  }

  // Keep the latest legs in a ref for event handlers that compose two edits
  // in the same tick. The ref is synced after commit, never during render.
  useEffect(() => {
    legsRef.current = legs;
  }, [legs]);

  // A leg from a different slate can survive in a hand-edited URL. Keep it out
  // of pricing and tell the user instead of sending an invalid request.
  const validLegs = useMemo(
    () =>
      legs.filter((leg) => {
        const player = playersById.get(leg.player_id);
        return player != null && player.markets[leg.stat] != null;
      }),
    [legs, playersById]
  );
  // Preserve hand-edited legs that don't resolve yet instead of silently
  // dropping them from the URL.
  const invalidLegs = legs.length - validLegs.length;

  const activeLegs = useMemo(() => {
    const map = new Map<string, PropLeg>();
    for (const leg of validLegs) {
      map.set(legKey(leg.player_id, leg.stat), leg);
    }
    return map;
  }, [validLegs]);

  const commitLegs = (updater: (current: PropLeg[]) => PropLeg[]) => {
    const current = legsRef.current;
    const next = updater(current);
    if (serializeLegs(next) === serializeLegs(current)) return;
    legsRef.current = next;
    setLegs(next);
    updateParams({ parlay: serializeLegs(next) || null });
  };

  const toggleMarket = (player: PlayerProps, stat: PropStat) => {
    const key = legKey(player.player_id, stat);
    commitLegs((current) => {
      if (current.some((leg) => legKey(leg.player_id, leg.stat) === key)) {
        return current.filter(
          (leg) => legKey(leg.player_id, leg.stat) !== key
        );
      }
      if (current.length >= maxLegs) return current;
      const market = player.markets[stat];
      return [
        ...current,
        {
          player_id: player.player_id,
          stat,
          line: market.line,
          direction: "over",
        },
      ];
    });
  };

  const selectDate = (date: string) => {
    legsRef.current = [];
    setLegs([]);
    updateParams({ date, game: null, parlay: null });
  };

  const selectGame = (gameId: string) => {
    updateParams({
      game: selectedGame?.game_id === gameId ? null : gameId,
    });
  };

  const changeAvailability = (value: boolean) => {
    setAvailability(value);
    updateParams({ avail: value ? "1" : null });
  };

  const changeOdds = (value: string) => {
    setOdds(value);
    updateParams({ odds: value || null });
  };

  if (slateQuery.isLoading) return <PropsSkeleton />;

  if (slateQuery.isError || !slate) {
    const message =
      slateQuery.error instanceof ApiError
        ? slateQuery.error.message
        : "Could not load player projections. Check the API and try again.";
    return (
      <div className="panel p-6">
        <p className="eyebrow">Slate status</p>
        <p className="font-display mt-2 text-[22px] font-extrabold text-ink">
          Player props unavailable
        </p>
        <p className="mt-1.5 max-w-xl text-[12.5px] leading-5 text-muted">
          {message}
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => slateQuery.refetch()}
            className="btn btn-primary"
          >
            Try again
          </button>
          {dates.length > 0 && (
            <button
              type="button"
              onClick={() => selectDate(dates[0].date)}
              className="btn"
            >
              Go to next slate
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <DateRail
        dates={dates}
        activeDate={slate.date}
        loading={datesQuery.isLoading}
        onSelect={selectDate}
      />

      {((features?.prop_games ?? null) != null ||
        (features && !features.alternate_lines)) && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-court/20 bg-court-soft px-3 py-2 text-[12px] leading-4 text-court">
          <span className="font-bold uppercase tracking-[0.1em]">
            {user?.plan.name ?? "Current"} plan
          </span>
          {(features?.prop_games ?? null) != null && (
            <span>
              {features?.prop_games} props{" "}
              {features?.prop_games === 1 ? "game" : "games"} per slate.
            </span>
          )}
          {features && !features.alternate_lines && (
            <span>Primary lines only.</span>
          )}
          <Link href="/account" className="text-link ml-auto shrink-0">
            Compare plans
          </Link>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-baseline gap-1.5 text-[12px] text-muted">
          <span className="stat-value text-[15px] text-ink">
            {games.length}
          </span>
          {games.length === 1 ? "game" : "games"}
          <span aria-hidden="true">·</span>
          <span className="stat-value text-[15px] text-ink">
            {totalPlayers}
          </span>
          projected players
        </p>
        <p className="text-[11px] text-muted">
          Tap a market to add it. Prices are model probabilities, not book
          quotes.
        </p>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px] xl:items-start">
        <div className="flex min-w-0 flex-col gap-4">
          <GameRail
            games={games}
            selectedId={selectedGame?.game_id ?? null}
            onSelect={selectGame}
          />

          {selectedGame ? (
            <ProjectionBoard
              game={selectedGame}
              slateDate={slate.date}
              activeLegs={activeLegs}
              includeAvailability={availability}
              limitReached={validLegs.length >= maxLegs}
              onToggle={toggleMarket}
            />
          ) : (
            <div className="panel p-6 text-center">
              <p className="text-[12.5px] text-muted">
                No games are scheduled on this date.
              </p>
            </div>
          )}
        </div>

        <div id="parlay-slip" className="scroll-mt-40 xl:sticky xl:top-[148px]">
          {parlayEnabled ? (
            <ParlaySlip
              slate={slate}
              playersById={playersById}
              legs={validLegs}
              invalidLegs={invalidLegs}
              maxLegs={maxLegs}
              includeAvailability={availability}
              onIncludeAvailabilityChange={changeAvailability}
              odds={odds}
              onOddsChange={changeOdds}
              onPatchLeg={(index, patch) => {
                const target = validLegs[index];
                if (!target) return;
                const targetKey = legKey(target.player_id, target.stat);
                commitLegs((current) =>
                  current.map((leg) =>
                    legKey(leg.player_id, leg.stat) === targetKey
                      ? { ...leg, ...patch }
                      : leg
                  )
                );
              }}
              onRemoveLeg={(index) => {
                const target = validLegs[index];
                if (!target) return;
                const targetKey = legKey(target.player_id, target.stat);
                commitLegs((current) =>
                  current.filter(
                    (leg) => legKey(leg.player_id, leg.stat) !== targetKey
                  )
                );
              }}
              onClear={() => commitLegs(() => [])}
            />
          ) : (
            <ParlayUpsell legCount={validLegs.length} />
          )}
        </div>
      </div>

      {validLegs.length > 0 && (
        <a
          href="#parlay-slip"
          className="fixed inset-x-4 bottom-[calc(4.25rem+env(safe-area-inset-bottom))] z-30 flex items-center justify-between gap-3 rounded-lg bg-league px-4 py-3 text-league-ink shadow-[0_18px_40px_-18px_rgb(0_0_0/0.6)] xl:hidden"
        >
          <span className="text-[11.5px] font-semibold">
            {validLegs.length} {validLegs.length === 1 ? "leg" : "legs"} in slip
          </span>
          <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-white underline decoration-white/50 underline-offset-4">
            Review slip
            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M9 18l6-6-6-6" />
            </svg>
          </span>
        </a>
      )}
    </div>
  );
}
