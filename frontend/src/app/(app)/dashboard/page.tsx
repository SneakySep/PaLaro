"use client";

import {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { usePathname, useSearchParams } from "next/navigation";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import {
  ApiError,
  getGames,
  getModelMetrics,
  getPropDates,
  getSeasons,
  getTeams,
  getUpcomingPredictions,
} from "@/lib/api";
import { addIsoDays, easternTodayIso, easternYear } from "@/lib/slateDate";
import type { Game } from "@/lib/types";
import { PredictionCard } from "@/components/PredictionCard";
import { GameCard } from "@/components/GameCard";
import { GameFilters, type GameFilterState } from "@/components/GameFilters";
import { SlateRail } from "@/components/dashboard/SlateRail";
import { TeamBadge } from "@/components/ui/TeamBadge";
import { SectionHeader } from "@/components/ui/SectionHeader";
import { EmptyState } from "@/components/ui/EmptyState";
import { useAuth } from "@/components/auth/AuthProvider";

const PropsWorkspace = dynamic(
  () =>
    import("@/components/PropsWorkspace").then((mod) => mod.PropsWorkspace),
  {
    loading: () => (
      <div
        role="status"
        aria-label="Loading player props"
        aria-busy="true"
        className="panel h-72 animate-pulse"
      />
    ),
  }
);

const GameDetailDrawer = dynamic(
  () =>
    import("@/components/GameDetailDrawer").then(
      (mod) => mod.GameDetailDrawer
    ),
  { ssr: false }
);

type Tab = "predictions" | "browse" | "props";

const PAGE_SIZE = 50;

const TABS = [
  { id: "predictions", label: "Upcoming", short: "Upcoming" },
  { id: "browse", label: "Browse games", short: "Browse" },
  { id: "props", label: "Player props", short: "Props" },
] as const;

const EMPTY_FILTERS: GameFilterState = {
  status: "",
  team: "",
  season: "",
  dateFrom: "",
  dateTo: "",
};

function parseStatus(value: string | null): GameFilterState["status"] {
  return value === "scheduled" || value === "final" ? value : "";
}

function groupByDate(games: Game[]): [string, Game[]][] {
  const map = new Map<string, Game[]>();
  for (const g of games) {
    const list = map.get(g.date) ?? [];
    list.push(g);
    map.set(g.date, list);
  }
  return [...map.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
}

function parseIsoDate(iso: string): Date {
  const [year, month, day] = iso.split("-").map(Number);
  if (!year || !month || !day) return new Date(iso);
  return new Date(year, month - 1, day, 12);
}

function formatDayLabel(iso: string): { primary: string; secondary: string } {
  const d = parseIsoDate(iso);
  const isToday = iso === easternTodayIso();
  const sameYear = d.getFullYear() === easternYear();

  if (isToday) {
    return {
      primary: "Today",
      secondary: d.toLocaleDateString("en-US", {
        weekday: "short",
        month: "short",
        day: "numeric",
      }),
    };
  }

  return {
    primary: d.toLocaleDateString("en-US", { weekday: "long" }),
    secondary: d.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      ...(sameYear ? {} : { year: "numeric" }),
    }),
  };
}

function DateHeading({ iso, count }: { iso: string; count: number }) {
  const { primary, secondary } = formatDayLabel(iso);
  const isToday = primary === "Today";

  return (
    <div className="flex items-center gap-2.5 border-b border-line pb-2">
      <span
        className={`h-2 w-2 rounded-[2px] ${
          isToday ? "bg-court" : "bg-line-strong"
        }`}
        aria-hidden="true"
      />
      <h2 className="font-display text-[18px] font-extrabold uppercase tracking-[0.01em] text-ink">
        {primary}
      </h2>
      <span className="text-[11.5px] text-muted">{secondary}</span>
      <span className="stat-value ml-auto text-[12px] text-muted">
        {count} {count === 1 ? "game" : "games"}
      </span>
    </div>
  );
}

function SlateStat({
  label,
  value,
  detail,
  highlight = false,
}: {
  label: string;
  value: string;
  detail?: string;
  highlight?: boolean;
}) {
  return (
    <div
      className={`px-4 py-4 ${
        highlight ? "bg-league text-league-ink" : "bg-surface"
      }`}
    >
      <p
        className={`whitespace-nowrap text-[11px] font-bold uppercase tracking-[0.12em] ${
          highlight ? "text-league-muted" : "text-muted"
        }`}
      >
        {label}
      </p>
      <p
        className={`stat-value mt-2 text-[30px] xl:text-[34px] ${
          highlight ? "text-league-ink" : "text-ink"
        }`}
      >
        {value}
      </p>
      {detail && (
        <p
          className={`mt-1.5 text-[11px] leading-4 ${
            highlight ? "text-league-muted" : "text-muted"
          }`}
        >
          {detail}
        </p>
      )}
    </div>
  );
}

/** Skeleton matching the real card height, so the layout does not jump. */
function PredictionSkeleton() {
  return (
    <div className="panel p-5">
      <div className="flex items-center justify-between">
        <div className="skeleton h-3 w-16 rounded-full" />
        <div className="skeleton h-5 w-24 rounded-full" />
      </div>
      <div className="mt-5 flex items-center justify-between">
        <div className="flex flex-col gap-2">
          <div className="skeleton h-14 w-14 rounded-[12px]" />
          <div className="skeleton h-3 w-16 rounded" />
          <div className="skeleton h-2.5 w-9 rounded" />
        </div>
        <div className="skeleton h-3 w-5 rounded" />
        <div className="flex flex-col items-end gap-2">
          <div className="skeleton h-14 w-14 rounded-[12px]" />
          <div className="skeleton h-3 w-16 rounded" />
          <div className="skeleton h-2.5 w-9 rounded" />
        </div>
      </div>
      <div className="mt-5">
        <div className="skeleton h-2.5 w-24 rounded" />
        <div className="skeleton mt-2.5 h-2.5 w-full rounded-full" />
      </div>
      <div className="skeleton mt-4 h-3 w-28 rounded" />
      <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
        <div className="skeleton h-2.5 w-24 rounded" />
        <div className="skeleton h-2.5 w-20 rounded" />
      </div>
    </div>
  );
}

function GameSkeleton() {
  return (
    <div className="panel flex items-center justify-between px-4 py-3">
      <div className="flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <div className="skeleton h-7 w-7 rounded-[7px]" />
          <div className="skeleton h-3.5 w-24 rounded" />
        </div>
        <div className="flex items-center gap-2">
          <div className="skeleton h-7 w-7 rounded-[7px]" />
          <div className="skeleton h-3.5 w-28 rounded" />
        </div>
      </div>
      <div className="flex flex-col items-end gap-2">
        <div className="skeleton h-2.5 w-12 rounded" />
        <div className="skeleton h-8 w-10 rounded" />
      </div>
    </div>
  );
}

function ShellSkeleton() {
  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[500px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <div
        className="relative mx-auto w-full max-w-[1440px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6"
        role="status"
        aria-label="Loading dashboard"
        aria-busy="true"
      >
        <div className="mb-7">
          <div className="skeleton h-2.5 w-28 rounded" />
          <div className="mt-3 flex gap-2 overflow-hidden">
            {Array.from({ length: 6 }).map((_, i) => (
              <div
                key={i}
                className="skeleton h-[86px] w-[172px] shrink-0 rounded-xl"
              />
            ))}
          </div>
        </div>
        <div className="skeleton h-3 w-24 rounded" />
        <div className="skeleton mt-3 h-12 w-72 rounded-lg" />
        <div className="skeleton mt-3 h-4 w-80 rounded" />
        <div className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="bg-surface px-4 py-4">
              <div className="skeleton h-2.5 w-16 rounded" />
              <div className="skeleton mt-2 h-8 w-14 rounded" />
            </div>
          ))}
        </div>
        <div className="skeleton mt-5 h-11 w-full rounded-lg sm:w-80" />
        <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <PredictionSkeleton key={i} />
          ))}
        </div>
      </div>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <Suspense fallback={<ShellSkeleton />}>
      <HomeContent />
    </Suspense>
  );
}

function HomeContent() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [selectedGame, setSelectedGame] = useState<Game | null>(null);
  const [drawerReady, setDrawerReady] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const searchKey = searchParams.toString();

  const openGame = useCallback((game: Game) => {
    setDrawerReady(true);
    setSelectedGame(game);
  }, []);

  // URL params are client state (tab, filters, prop slate, parlay slip). Keep
  // the latest serialized params in a ref so two updates in the same tick
  // compose instead of each overwriting the other from a stale render.
  const paramsRef = useRef(searchKey);
  useEffect(() => {
    paramsRef.current = searchKey;
  }, [searchKey]);

  const tab: Tab =
    searchParams.get("tab") === "browse"
      ? "browse"
      : searchParams.get("tab") === "props"
        ? "props"
        : "predictions";

  const filters = useMemo<GameFilterState>(
    () => ({
      status: parseStatus(searchParams.get("status")),
      team: searchParams.get("team") ?? "",
      season: searchParams.get("season") ?? "",
      dateFrom: searchParams.get("from") ?? "",
      dateTo: searchParams.get("to") ?? "",
    }),
    [searchParams]
  );

  const offset = Math.max(0, Number(searchParams.get("offset") ?? "0") || 0);

  const updateParams = useCallback(
    (patch: Record<string, string | number | null>) => {
      const params = new URLSearchParams(paramsRef.current);
      for (const [key, value] of Object.entries(patch)) {
        if (value === null || value === "") params.delete(key);
        else params.set(key, String(value));
      }
      const qs = params.toString();
      paramsRef.current = qs;
      // Native history keeps this client-only state instant (no RSC request
      // per keystroke) while still syncing useSearchParams. Shareable URLs
      // replace rather than push so the back button leaves the page.
      window.history.replaceState(
        null,
        "",
        qs ? `${pathname}?${qs}` : pathname
      );
    },
    [pathname]
  );

  const setTab = (next: Tab) => {
    updateParams({ tab: next === "predictions" ? null : next });
    const reduceMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  };

  const setFilters = useCallback(
    (next: GameFilterState) => {
      updateParams({
        status: next.status || null,
        team: next.team || null,
        season: next.season || null,
        from: next.dateFrom || null,
        to: next.dateTo || null,
        offset: null,
      });
    },
    [updateParams]
  );

  const goToOffset = (next: number) => {
    updateParams({ offset: next > 0 ? next : null });
    const reduceMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  };

  const { user } = useAuth();
  const fullArchive = user?.plan.features.archive === "full";
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: getTeams });
  const seasonsQuery = useQuery({ queryKey: ["seasons"], queryFn: getSeasons });
  const seasonOptions = useMemo(() => {
    const list = seasonsQuery.data ?? [];
    return fullArchive ? list : list.slice(0, 2);
  }, [seasonsQuery.data, fullArchive]);
  const metricsQuery = useQuery({
    queryKey: ["model-metrics"],
    queryFn: getModelMetrics,
  });

  const upcomingQuery = useQuery({
    queryKey: ["upcoming-predictions"],
    queryFn: () => getUpcomingPredictions(7),
    // Upcoming scoring is comparatively expensive and only renders on the
    // predictions tab. Scoping it keeps direct props/browse links from waiting
    // behind it (and from re-running it every minute).
    enabled: tab === "predictions",
    refetchInterval: 60_000,
  });

  // The dates endpoint is cheap and already powers the props rail. Sharing the
  // same query key lets the page header and the props workspace dedupe it.
  const propDatesQuery = useQuery({
    queryKey: ["prop-dates"],
    queryFn: getPropDates,
    enabled: tab !== "predictions",
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
  });

  const gamesQuery = useQuery({
    queryKey: ["games", filters, offset],
    queryFn: () =>
      getGames({
        status: filters.status || undefined,
        team: filters.team || undefined,
        season: filters.season ? Number(filters.season) : undefined,
        dateFrom: filters.dateFrom || undefined,
        dateTo: filters.dateTo || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
    placeholderData: keepPreviousData,
    // Keep completed results current while the archive is open.
    refetchInterval: 5 * 60_000,
  });

  const games = gamesQuery.data?.games;
  const totalGames = gamesQuery.data?.total;
  const grouped = useMemo(() => groupByDate(games ?? []), [games]);

  const gameCount = games?.length ?? 0;
  const showingFrom = gameCount > 0 ? offset + 1 : 0;
  const showingTo = Math.min(offset + gameCount, totalGames ?? 0);
  const canGoBack = offset > 0;
  const canGoForward =
    totalGames != null && offset + gameCount < totalGames;

  const predictions = upcomingQuery.data;
  const predictionsByDate = useMemo(() => {
    const map = new Map<string, NonNullable<typeof predictions>>();
    for (const p of predictions ?? []) {
      const list = map.get(p.game_date) ?? [];
      list.push(p);
      map.set(p.game_date, list);
    }
    return [...map.entries()].sort((a, b) => (a[0] < b[0] ? -1 : 1));
  }, [predictions]);

  const todayIso = easternTodayIso();
  const featuredGameId = useMemo(() => {
    if (!predictions || predictions.length === 0) return null;
    return (
      predictions.find((p) => p.game_date === todayIso)?.game_id ??
      predictions[0].game_id
    );
  }, [predictions, todayIso]);
  const horizonIso = addIsoDays(todayIso, 7);
  const propDates = propDatesQuery.data?.dates;
  const propUpcomingCount =
    propDates != null
      ? propDates
          .filter(
            (entry) => entry.date >= todayIso && entry.date <= horizonIso
          )
          .reduce((sum, entry) => sum + entry.games, 0)
      : null;
  const propTodayCount =
    propDates?.find((entry) => entry.date === todayIso)?.games ?? null;

  const todayCount =
    tab === "predictions"
      ? predictions?.filter((p) => p.game_date === todayIso).length ?? null
      : propTodayCount;
  const upcomingCount =
    tab === "predictions" ? (predictions?.length ?? null) : propUpcomingCount;
  const accuracy = metricsQuery.data?.accuracy;
  const accuracyLabel =
    accuracy != null ? `${(accuracy * 100).toFixed(1)}%` : "—";

  const hasFilters =
    filters.status !== "" ||
    filters.team !== "" ||
    filters.season !== "" ||
    filters.dateFrom !== "" ||
    filters.dateTo !== "";

  const activeFilterCount = [
    filters.status !== "",
    filters.team !== "",
    filters.season !== "",
    filters.dateFrom !== "" || filters.dateTo !== "",
  ].filter(Boolean).length;

  const pageTitle =
    tab === "predictions"
      ? "The next 7 days"
      : tab === "props"
        ? "Player props"
        : "Game archive";
  const pageSubtitle =
    tab === "predictions"
      ? upcomingCount != null
        ? `${upcomingCount} games across the next 7 days.`
        : "Scoring the next seven days."
      : tab === "props"
        ? "Every player's projected line, priced market by market. Build a parlay and simulate the joint outcome."
        : hasFilters && totalGames != null
          ? `${totalGames.toLocaleString()} games match the current filters.`
          : totalGames != null
            ? `${totalGames.toLocaleString()} games across ${
                seasonOptions.length
              } seasons.`
            : "Every game in the archive.";

  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[520px] overflow-hidden">
        <div className="court-lines" />
      </div>

      <div className="relative mx-auto w-full max-w-[1440px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6">
        <SlateRail onSelect={openGame} />

        <motion.main
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, ease: "easeOut" }}
        >
          <SectionHeader
            eyebrow={
              tab === "predictions"
                ? "Next 7 days"
                : tab === "props"
                  ? "Slate projections"
                  : "All seasons, newest first"
            }
            title={pageTitle}
            description={pageSubtitle}
          />

          <div className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line shadow-[var(--panel-shadow)] sm:grid-cols-4">
            <SlateStat
              highlight
              label="Next 7 days"
              value={upcomingCount != null ? String(upcomingCount) : "—"}
              detail="Slate dates: US Eastern"
            />
            <SlateStat
              label="Today"
              value={todayCount != null ? String(todayCount) : "—"}
              detail="US Eastern date"
            />
            <SlateStat
              label={tab === "browse" && hasFilters ? "Matching" : "Games"}
              value={totalGames != null ? totalGames.toLocaleString() : "—"}
              detail={
                tab === "browse" && hasFilters
                  ? "match filters"
                  : "in the archive"
              }
            />
            <SlateStat
              label="Accuracy"
              value={accuracyLabel}
              detail="chronological holdout · not a guarantee"
            />
          </div>

          <div className="sticky top-[92px] z-30 -mx-4 mt-5 border-b border-line bg-canvas/90 px-4 backdrop-blur-md sm:-mx-8 sm:px-8">
            <div
              role="tablist"
              aria-label="Dashboard view"
              className="no-scrollbar flex gap-1 overflow-x-auto"
            >
              {TABS.map((t, index) => {
                const selected = tab === t.id;
                const count =
                  t.id === "predictions"
                    ? upcomingCount
                    : t.id === "browse"
                      ? (totalGames ?? null)
                      : null;
                const onKeyDown = (
                  event: React.KeyboardEvent<HTMLButtonElement>
                ) => {
                  let nextIndex = index;
                  if (event.key === "ArrowRight") {
                    nextIndex = (index + 1) % TABS.length;
                  } else if (event.key === "ArrowLeft") {
                    nextIndex = (index - 1 + TABS.length) % TABS.length;
                  } else if (event.key === "Home") {
                    nextIndex = 0;
                  } else if (event.key === "End") {
                    nextIndex = TABS.length - 1;
                  } else {
                    return;
                  }
                  event.preventDefault();
                  setTab(TABS[nextIndex].id);
                  tabRefs.current[nextIndex]?.focus();
                };
                return (
                  <button
                    key={t.id}
                    ref={(element) => {
                      tabRefs.current[index] = element;
                    }}
                    id={`${t.id}-tab`}
                    type="button"
                    role="tab"
                    aria-label={
                      count != null
                        ? `${t.label}, ${count.toLocaleString()}`
                        : t.label
                    }
                    aria-selected={selected}
                    aria-controls={`${t.id}-panel`}
                    tabIndex={selected ? 0 : -1}
                    onClick={() => setTab(t.id)}
                    onKeyDown={onKeyDown}
                    className={`relative flex min-h-11 shrink-0 items-center gap-2 px-3 text-[12.5px] font-semibold transition-colors sm:px-3.5 ${
                      selected ? "text-ink" : "text-muted hover:text-ink"
                    }`}
                  >
                    <span className="sm:hidden">{t.short}</span>
                    <span className="hidden sm:inline">{t.label}</span>
                    {count != null && (
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[11px] tabular-nums ${
                          selected
                            ? "bg-court-soft text-court"
                            : "bg-surface-muted text-muted"
                        }`}
                      >
                        {count.toLocaleString()}
                      </span>
                    )}
                    {selected && (
                      <span
                        className="absolute inset-x-2 bottom-0 h-[2px] rounded-full bg-court"
                        aria-hidden="true"
                      />
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {tab === "predictions" && (
              <section
                id="predictions-panel"
                role="tabpanel"
                aria-labelledby="predictions-tab"
                aria-busy={upcomingQuery.isLoading}
                className="mt-6 flex flex-col gap-7"
              >
                {upcomingQuery.isLoading && (
                  <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                    {Array.from({ length: 6 }).map((_, i) => (
                      <PredictionSkeleton key={i} />
                    ))}
                  </div>
                )}

                {upcomingQuery.isError && (
                  <div className="rounded-2xl border border-signal/25 bg-signal-soft p-4">
                    <p className="text-[13px] font-medium text-signal">
                      {upcomingQuery.error instanceof ApiError &&
                      upcomingQuery.error.status === 503
                        ? "Predictions are temporarily unavailable while the model loads."
                        : "We couldn't load upcoming predictions. Try again in a moment."}
                    </p>
                    <button
                      type="button"
                      onClick={() => upcomingQuery.refetch()}
                      className="btn mt-3 min-h-9"
                    >
                      Try again
                    </button>
                  </div>
                )}

                {upcomingQuery.isSuccess &&
                  upcomingQuery.data.length === 0 && (
                    <EmptyState
                      title="No games in the next 7 days"
                      description="The slate is clear. Browse the archive to see how the model has priced recent games."
                      action={
                        <button
                          type="button"
                          onClick={() => setTab("browse")}
                          className="btn btn-primary"
                        >
                          Browse the archive
                        </button>
                      }
                    />
                  )}

                {predictionsByDate.map(([date, preds]) => {
                  const featured = preds.find(
                    (p) => p.game_id === featuredGameId
                  );
                  const rest = preds.filter(
                    (p) => p.game_id !== featuredGameId
                  );
                  return (
                    <div key={date} className="flex flex-col gap-3">
                      <DateHeading iso={date} count={preds.length} />
                      {featured && (
                        <PredictionCard
                          key={featured.game_id}
                          prediction={featured}
                          trainedThrough={metricsQuery.data?.trained_through}
                          featured
                        />
                      )}
                      {rest.length > 0 && (
                        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                          {rest.map((p) => (
                            <PredictionCard
                              key={p.game_id}
                              prediction={p}
                              trainedThrough={metricsQuery.data?.trained_through}
                            />
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </section>
            )}

            {tab === "browse" && (
              <section
                id="browse-panel"
                role="tabpanel"
                aria-labelledby="browse-tab"
                aria-busy={gamesQuery.isLoading}
                className="mt-6"
              >
                {(teamsQuery.isError || seasonsQuery.isError) && (
                  <div className="mb-4 rounded-2xl border border-gold/30 bg-gold-soft px-4 py-3 text-[12.5px] text-gold">
                    Some filter options couldn&apos;t load. You can still browse
                    games with the filters that are available.
                  </div>
                )}

                <div className="grid gap-5 xl:grid-cols-[280px_minmax(0,1fr)] xl:items-start">
                  <div className="min-w-0 xl:sticky xl:top-[150px] xl:max-h-[calc(100vh-11rem)] xl:overflow-y-auto">
                    <button
                      type="button"
                      onClick={() => setFiltersOpen((open) => !open)}
                      aria-expanded={filtersOpen}
                      aria-controls="game-filters"
                      className="btn mb-2 w-full justify-between xl:hidden"
                    >
                      <span className="inline-flex items-center gap-2">
                        <svg
                          width="14"
                          height="14"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                          strokeLinecap="round"
                          aria-hidden="true"
                        >
                          <path d="M4 6h16M7 12h10M10 18h4" />
                        </svg>
                        Filters
                        {activeFilterCount > 0 && (
                          <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-court px-1 text-[11px] font-bold text-white dark:text-[#06101f]">
                            {activeFilterCount}
                          </span>
                        )}
                      </span>
                      <span className="text-muted">
                        {filtersOpen ? "Hide" : "Show"}
                      </span>
                    </button>
                    <div
                      id="game-filters"
                      className={filtersOpen ? "block" : "hidden xl:block"}
                    >
                      <GameFilters
                        value={filters}
                        onChange={setFilters}
                        teams={teamsQuery.data ?? []}
                        seasons={seasonOptions}
                        resultCount={totalGames}
                        isFetching={gamesQuery.isFetching}
                      />
                    </div>
                  </div>

                  <div className="flex min-w-0 flex-col gap-5">
                    {gamesQuery.isLoading && (
                      <div className="grid gap-2 sm:grid-cols-2 2xl:grid-cols-3">
                        {Array.from({ length: 9 }).map((_, i) => (
                          <GameSkeleton key={i} />
                        ))}
                      </div>
                    )}

                {gamesQuery.isError && (
                  <div className="rounded-2xl border border-signal/25 bg-signal-soft p-4">
                    <p className="text-[13px] font-medium text-signal">
                      {gamesQuery.error instanceof ApiError
                        ? gamesQuery.error.message
                        : "We couldn't load games. Check your connection and try again."}
                    </p>
                    <button
                      type="button"
                      onClick={() => gamesQuery.refetch()}
                      className="btn mt-3 min-h-9"
                    >
                      Try again
                    </button>
                  </div>
                )}

                {gamesQuery.isSuccess && gameCount === 0 && (
                  <EmptyState
                    title="No games match these filters"
                    description={
                      hasFilters
                        ? "Try widening the date range or clearing the team and season filters."
                        : offset > 0
                          ? "This page is past the end of the archive."
                          : "There are no games in the archive yet."
                    }
                    action={
                      hasFilters ? (
                        <button
                          type="button"
                          onClick={() => setFilters(EMPTY_FILTERS)}
                          className="btn btn-primary"
                        >
                          Clear all filters
                        </button>
                      ) : offset > 0 ? (
                        <button
                          type="button"
                          onClick={() => goToOffset(0)}
                          className="btn"
                        >
                          Back to the first page
                        </button>
                      ) : undefined
                    }
                  />
                )}

                {grouped.map(([date, dateGames]) => (
                  <div key={date} className="flex flex-col gap-2.5">
                    <DateHeading iso={date} count={dateGames.length} />
                    <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
                      {dateGames.map((g) => (
                        <button
                          key={g.game_id}
                          type="button"
                          onClick={() => openGame(g)}
                          aria-haspopup="dialog"
                          className="block w-full cursor-pointer rounded-xl text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-court focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
                        >
                          <GameCard game={g} />
                        </button>
                      ))}
                    </div>
                  </div>
                ))}

                {gamesQuery.isSuccess &&
                  totalGames != null &&
                  totalGames > 0 && (
                    <div className="mt-1 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface px-4 py-3">
                      <p className="text-[11.5px] text-muted">
                        Showing{" "}
                        <span className="stat-value text-[13px] text-ink">
                          {showingFrom}–{showingTo}
                        </span>{" "}
                        of{" "}
                        <span className="stat-value text-[13px] text-ink">
                          {totalGames.toLocaleString()}
                        </span>{" "}
                        games
                      </p>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            goToOffset(Math.max(0, offset - PAGE_SIZE))
                          }
                          disabled={!canGoBack || gamesQuery.isFetching}
                          className="btn"
                        >
                          <svg
                            width="13"
                            height="13"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="2.2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            aria-hidden="true"
                          >
                            <path d="M15 18l-6-6 6-6" />
                          </svg>
                          Previous
                        </button>
                        <button
                          type="button"
                          onClick={() => goToOffset(offset + PAGE_SIZE)}
                          disabled={!canGoForward || gamesQuery.isFetching}
                          className="btn"
                        >
                          Next
                          <svg
                            width="13"
                            height="13"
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
                        </button>
                      </div>
                    </div>
                  )}
                  </div>
                </div>
              </section>
            )}

            {tab === "props" && (
              <section
                id="props-panel"
                role="tabpanel"
                aria-labelledby="props-tab"
                className="mt-7"
              >
                <PropsWorkspace
                  dateParam={searchParams.get("date") ?? ""}
                  gameParam={searchParams.get("game") ?? ""}
                  legsParam={searchParams.get("parlay") ?? ""}
                  includeAvailability={searchParams.get("avail") === "1"}
                  oddsParam={searchParams.get("odds") ?? ""}
                  updateParams={updateParams}
                />
              </section>
            )}

            {teamsQuery.isSuccess && teamsQuery.data.length > 0 && (
              <footer className="mt-12 border-t border-line pt-6">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                    Teams
                  </h2>
                  <Link
                    href="/teams"
                    className="inline-flex items-center gap-1 text-[11.5px] font-medium text-muted transition-colors hover:text-ink"
                  >
                    All {teamsQuery.data.length} teams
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
                <div className="flex flex-wrap gap-1">
                  {teamsQuery.data.map((t) => (
                    <Link
                      key={t.abbr}
                      href={`/teams/${t.abbr}`}
                      aria-label={`View ${t.name}`}
                      className="rounded-[9px] p-0.5 transition-colors hover:bg-surface-muted"
                      title={`View ${t.name}`}
                    >
                      <TeamBadge abbr={t.abbr} size="md" />
                    </Link>
                  ))}
                </div>
                <p className="mt-4 text-[11px] text-muted">
                  Team logos are property of their respective NBA teams.
                </p>
              </footer>
            )}
        </motion.main>
      </div>

      {drawerReady && (
        <GameDetailDrawer
          game={selectedGame}
          onClose={() => setSelectedGame(null)}
        />
      )}
    </div>
  );
}
