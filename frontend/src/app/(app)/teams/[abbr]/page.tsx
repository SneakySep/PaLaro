"use client";

import { Suspense, use, useState } from "react";
import Link from "next/link";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { ApiError, getTeamDetail } from "@/lib/api";
import type { FormBucket } from "@/lib/types";
import { readableOn, teamColor } from "@/lib/teamColors";
import { useAuth } from "@/components/auth/AuthProvider";
import { TeamBadge } from "@/components/ui/TeamBadge";
import { EmptyState } from "@/components/ui/EmptyState";

type SeasonSelection = number | "all";

function winPct(bucket: FormBucket): string {
  if (bucket.games === 0) return "—";
  return `${Math.round(bucket.win_rate * 100)}%`;
}

function StatCell({
  label,
  bucket,
  accent,
}: {
  label: string;
  bucket: FormBucket;
  accent: string;
}) {
  return (
    <div className="bg-surface p-4">
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
          {label}
        </p>
        <p className="stat-value text-[11px] text-muted">
          {winPct(bucket)}
        </p>
      </div>
      <p className="stat-value mt-2 text-[30px] text-ink">
        {bucket.wins}
        <span className="mx-1 text-muted">–</span>
        {bucket.losses}
      </p>
      <div className="mt-3 h-1.5 w-full overflow-hidden rounded-[2px] bg-surface-muted">
        <div
          className="h-full rounded-[2px] transition-[width] duration-500"
          style={{
            width: `${Math.round(bucket.win_rate * 100)}%`,
            backgroundColor: accent,
          }}
        />
      </div>
      <p className="mt-2 text-[11px] leading-relaxed text-muted">
        {bucket.games > 0
          ? `${bucket.pts_for} for · ${bucket.pts_against} against`
          : "No games played"}
      </p>
      {bucket.games > 0 && (
        <p className="text-[11px] font-medium text-muted">
          <span className="text-ink">
            {bucket.margin > 0 ? "+" : ""}
            {bucket.margin}
          </span>{" "}
          margin
        </p>
      )}
    </div>
  );
}

export default function TeamPage({
  params,
}: {
  params: Promise<{ abbr: string }>;
}) {
  return (
    <Suspense fallback={<TeamPageSkeleton />}>
      <TeamDetailView params={params} />
    </Suspense>
  );
}

function PageFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[420px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <div className="relative mx-auto w-full max-w-[1440px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6">
        {children}
      </div>
    </div>
  );
}

function TeamPageSkeleton() {
  return (
    <PageFrame>
      <div role="status" aria-label="Loading team" aria-busy="true">
        <div className="skeleton h-[196px] w-full rounded-lg" />
        <div className="mt-5 flex items-center justify-between">
          <div className="skeleton h-4 w-40 rounded" />
          <div className="skeleton h-9 w-32 rounded-lg" />
        </div>
        <div className="mt-4 grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="bg-surface p-4">
              <div className="skeleton h-2.5 w-12 rounded" />
              <div className="skeleton mt-2 h-7 w-16 rounded" />
              <div className="skeleton mt-3 h-1.5 w-full rounded-full" />
              <div className="skeleton mt-2 h-2.5 w-24 rounded" />
            </div>
          ))}
        </div>
        <div className="mt-6 grid gap-5 md:grid-cols-2">
          {Array.from({ length: 2 }).map((_, i) => (
            <div key={i} className="panel overflow-hidden">
              <div className="border-b border-line px-4 py-3">
                <div className="skeleton h-4 w-28 rounded" />
              </div>
              <div className="flex flex-col gap-2 p-3">
                {Array.from({ length: 5 }).map((_, j) => (
                  <div
                    key={j}
                    className="skeleton h-9 w-full rounded-lg"
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </PageFrame>
  );
}

function TeamDetailView({
  params,
}: {
  params: Promise<{ abbr: string }>;
}) {
  const { abbr } = use(params);
  const code = abbr.toUpperCase();
  const color = teamColor(code);
  const onColor = readableOn(color.primary);
  const { user } = useAuth();
  const fullArchive = user?.plan.features.archive === "full";

  // ``null`` means "use the team's latest season", which the API resolves.
  const [season, setSeason] = useState<SeasonSelection | null>(null);
  const allSeasons = season === "all";
  const selectedSeason = typeof season === "number" ? season : undefined;

  const { data, isLoading, isFetching, isError, error } = useQuery({
    queryKey: ["team", code, season ?? "latest"],
    queryFn: () => getTeamDetail(code, selectedSeason, allSeasons),
    placeholderData: keepPreviousData,
  });

  if (isLoading) {
    return <TeamPageSkeleton />;
  }

  if (isError || !data) {
    const message =
      error instanceof ApiError && error.status === 404
        ? "We couldn't find that team."
        : "We couldn't load this team right now.";
    return (
      <PageFrame>
        <EmptyState
          title={message}
          description="Head back to the archive to pick another team or game."
          action={
            <Link href="/?tab=browse" className="btn btn-primary">
              Back to games
            </Link>
          }
        />
      </PageFrame>
    );
  }

  const displayedSeason =
    season === "all"
      ? "all"
      : season != null
        ? String(season)
        : data.season != null
          ? String(data.season)
          : "";

  const seasonLabel =
    displayedSeason && displayedSeason !== "all"
      ? `${displayedSeason}-${String(Number(displayedSeason) + 1).slice(2)}`
      : "All seasons";

  const seasonOptions = fullArchive ? data.seasons : data.seasons.slice(0, 2);
  const archiveLimited = !fullArchive && data.seasons.length > 2;

  return (
    <PageFrame>
      <motion.main
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35, ease: "easeOut" }}
      >
        <header
          className="relative overflow-hidden rounded-lg p-6 ring-1 ring-black/10 sm:p-7 dark:ring-white/15"
          style={{ backgroundColor: color.primary, color: onColor }}
        >
          <span
            className="font-display pointer-events-none absolute -right-2 top-1/2 -translate-y-1/2 select-none text-[190px] font-black leading-none opacity-[0.09]"
            aria-hidden="true"
          >
            {data.abbr}
          </span>

          <div className="relative flex flex-wrap items-end justify-between gap-6">
            <div className="flex min-w-0 items-start gap-4">
              <span className="hidden shrink-0 sm:inline-flex">
                <TeamBadge abbr={data.abbr} size="lg" />
              </span>
              <div className="min-w-0">
                <p className="text-[9.5px] font-bold uppercase tracking-[0.16em] opacity-75">
                  {[data.conference, data.division].filter(Boolean).join(" · ") ||
                    "NBA"}
                </p>
                <h1 className="font-display mt-2 text-[38px] font-black leading-[0.95] tracking-[-0.015em] sm:text-[46px]">
                  {data.name}
                </h1>
                <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11.5px] font-medium opacity-90">
                  <span>{seasonLabel}</span>
                  {data.streak && (
                    <span>
                      Streak{" "}
                      <span className="stat-value text-[15px]">
                        {data.streak}
                      </span>
                    </span>
                  )}
                </div>
              </div>
            </div>

            <div className="text-right">
              <p className="text-[9.5px] font-bold uppercase tracking-[0.16em] opacity-70">
                Record
              </p>
              <p className="stat-value mt-1 text-[48px]">
                {data.overall.wins}
                <span className="mx-1 opacity-50">–</span>
                {data.overall.losses}
              </p>
              <p className="mt-1 text-[11px] font-medium opacity-80">
                {winPct(data.overall)} win rate
              </p>
            </div>
          </div>
        </header>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-baseline gap-2">
            <h2 className="font-display text-[19px] font-extrabold tracking-[-0.01em] text-ink">
              Season form
            </h2>
            <span className="text-[10.5px] text-muted">
              {isFetching ? "Updating…" : seasonLabel}
            </span>
          </div>

          <div className="flex items-center gap-2">
            {archiveLimited && (
              <Link href="/account" className="text-link text-[10.5px]">
                Older seasons on Pro
              </Link>
            )}
            <label htmlFor="team-season" className="sr-only">
              Season
            </label>
            <select
              id="team-season"
              value={displayedSeason}
              onChange={(e) => {
                const value = e.target.value;
                if (value === "all") setSeason("all");
                else if (value) setSeason(Number(value));
                else setSeason(null);
              }}
              className="control select-control"
            >
              {seasonOptions.length === 0 && (
                <option value="">No seasons</option>
              )}
              {fullArchive && (
                <option value="all">All seasons</option>
              )}
              {seasonOptions.map((s) => (
                <option key={s} value={String(s)}>
                  {s}-{String(s + 1).slice(2)}
                </option>
              ))}
            </select>
          </div>
        </div>

        <section
          aria-label="Season record"
          className="mt-4 grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line shadow-[var(--panel-shadow)] sm:grid-cols-4"
        >
          <StatCell label="Overall" bucket={data.overall} accent={color.primary} />
          <StatCell label="Home" bucket={data.home} accent={color.primary} />
          <StatCell label="Away" bucket={data.away} accent={color.primary} />
          <StatCell label="Last 10" bucket={data.last10} accent={color.primary} />
        </section>

        {data.ranking && (
          <section
            aria-label="Power ranking"
            className="mt-4 overflow-hidden rounded-2xl border border-line bg-surface shadow-[var(--panel-shadow)]"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
              <div>
                <p className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
                  Power ranking
                </p>
                <p className="mt-0.5 text-[11px] text-muted">
                  Net rating, recent form, schedule strength, and win rate.
                </p>
              </div>
              <p className="stat-value text-[26px] text-ink">
                #{data.ranking.rank}
                <span className="ml-1 font-sans text-[10px] font-medium text-muted">
                  of 30
                </span>
              </p>
            </div>
            <div className="grid grid-cols-2 gap-px bg-line sm:grid-cols-3 lg:grid-cols-6">
              {[
                {
                  label: "Power",
                  value: data.ranking.power_score.toFixed(1),
                },
                {
                  label: "Net rating",
                  value: `${
                    data.ranking.net_rating > 0 ? "+" : ""
                  }${data.ranking.net_rating.toFixed(1)}`,
                },
                {
                  label: "Off / Def",
                  value: `${data.ranking.off_rating.toFixed(
                    1
                  )} / ${data.ranking.def_rating.toFixed(1)}`,
                },
                {
                  label: "Pace",
                  value: data.ranking.pace.toFixed(1),
                },
                {
                  label: "Last 10",
                  value: `${data.ranking.last10_wins}–${data.ranking.last10_losses}`,
                },
                {
                  label: "Trend",
                  value:
                    data.ranking.trend > 0
                      ? `Up ${data.ranking.trend}`
                      : data.ranking.trend < 0
                        ? `Down ${Math.abs(data.ranking.trend)}`
                        : "Steady",
                },
              ].map((item) => (
                <div key={item.label} className="bg-surface px-4 py-3">
                  <p className="text-[8.5px] font-bold uppercase tracking-[0.12em] text-muted">
                    {item.label}
                  </p>
                  <p className="stat-value mt-1.5 text-[15px] text-ink">
                    {item.value}
                  </p>
                </div>
              ))}
            </div>
          </section>
        )}

        {data.ranking && (
          <section
            aria-label="Advanced team profile"
            className="mt-4 overflow-hidden rounded-2xl border border-line bg-surface shadow-[var(--panel-shadow)]"
          >
            <div className="border-b border-line px-4 py-3">
              <p className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
                Advanced profile
              </p>
            </div>
            <div className="grid grid-cols-2 gap-px bg-line sm:grid-cols-3 lg:grid-cols-6">
              {[
                {
                  label: "eFG%",
                  value: `${(data.ranking.efg_pct * 100).toFixed(1)}%`,
                },
                {
                  label: "TOV%",
                  value: `${(data.ranking.tov_pct * 100).toFixed(1)}%`,
                },
                {
                  label: "FT rate",
                  value: data.ranking.ft_rate.toFixed(2),
                },
                {
                  label: "REB rate",
                  value: `${(data.ranking.rebound_rate * 100).toFixed(1)}%`,
                },
                {
                  label: "SOS",
                  value: `${
                    data.ranking.sos > 0 ? "+" : ""
                  }${data.ranking.sos.toFixed(1)}`,
                },
                {
                  label: "Conf rank",
                  value:
                    data.ranking.conference_rank != null
                      ? `#${data.ranking.conference_rank}`
                      : "—",
                },
              ].map((item) => (
                <div key={item.label} className="bg-surface px-4 py-3">
                  <p className="text-[8.5px] font-bold uppercase tracking-[0.12em] text-muted">
                    {item.label}
                  </p>
                  <p className="stat-value mt-1.5 text-[15px] text-ink">
                    {item.value}
                  </p>
                </div>
              ))}
            </div>
          </section>
        )}

        <div className="mt-6 grid gap-5 md:grid-cols-2">
          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
              <h2 className="font-display text-[17px] font-extrabold tracking-[-0.01em] text-ink">
                Recent results
              </h2>
              <span className="stat-value text-[13px] text-muted">
                {data.recent.length}
              </span>
            </div>

            {data.recent.length === 0 ? (
              <p className="px-4 py-6 text-[12.5px] text-muted">
                No completed games.
              </p>
            ) : (
              <div className="divide-y divide-line">
                {data.recent.map((g) => {
                  const opp = g.is_home ? g.away_team : g.home_team;
                  const ptsFor = g.is_home ? g.home_points : g.away_points;
                  const ptsAgainst = g.is_home ? g.away_points : g.home_points;
                  return (
                    <div
                      key={g.game_id}
                      className="flex items-center justify-between gap-2 px-4 py-2.5 transition-colors hover:bg-surface-muted/40"
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        <span
                          className={`font-display flex h-5 w-5 shrink-0 items-center justify-center rounded-[4px] text-[10.5px] font-bold ${
                            g.won
                              ? "bg-positive-soft text-positive"
                              : "bg-signal-soft text-signal"
                          }`}
                          aria-label={g.won ? "Win" : "Loss"}
                        >
                          {g.won ? "W" : "L"}
                        </span>
                        <span className="text-[11px] text-muted">
                          {g.is_home ? "vs" : "@"}
                        </span>
                        <Link
                          href={`/teams/${opp}`}
                          aria-label={`View ${opp}`}
                          className="rounded"
                        >
                          <TeamBadge abbr={opp} size="sm" />
                        </Link>
                        <span className="min-w-0 truncate text-[12.5px] font-medium text-ink">
                          {teamColor(opp).name}
                        </span>
                      </div>
                      <div className="flex shrink-0 items-center gap-3">
                        <span className="text-[11px] text-muted">
                          {new Date(`${g.date}T12:00:00Z`).toLocaleDateString(
                            "en-US",
                            { month: "short", day: "numeric" }
                          )}
                        </span>
                        <span className="stat-value min-w-14 text-right text-[16px] text-ink">
                          {ptsFor != null && ptsAgainst != null
                            ? `${ptsFor}–${ptsAgainst}`
                            : "—"}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <section className="panel overflow-hidden">
            <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
              <h2 className="font-display text-[17px] font-extrabold tracking-[-0.01em] text-ink">
                Upcoming
              </h2>
              <span className="stat-value text-[13px] text-muted">
                {data.upcoming.length}
              </span>
            </div>

            {data.upcoming.length === 0 ? (
              <p className="px-4 py-6 text-[12.5px] text-muted">
                No scheduled games.
              </p>
            ) : (
              <div className="divide-y divide-line">
                {data.upcoming.map((g) => {
                  const opp = g.is_home ? g.away_team : g.home_team;
                  return (
                    <div
                      key={g.game_id}
                      className="flex items-center justify-between gap-2 px-4 py-2.5 transition-colors hover:bg-surface-muted/40"
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        <span className="text-[11px] text-muted">
                          {g.is_home ? "vs" : "@"}
                        </span>
                        <Link
                          href={`/teams/${opp}`}
                          aria-label={`View ${opp}`}
                          className="rounded"
                        >
                          <TeamBadge abbr={opp} size="sm" />
                        </Link>
                        <span className="min-w-0 truncate text-[12.5px] font-medium text-ink">
                          {teamColor(opp).name}
                        </span>
                      </div>
                      <span className="text-[11px] text-muted">
                        {new Date(`${g.date}T12:00:00Z`).toLocaleDateString(
                          "en-US",
                          { weekday: "short", month: "short", day: "numeric" }
                        )}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      </motion.main>
    </PageFrame>
  );
}
