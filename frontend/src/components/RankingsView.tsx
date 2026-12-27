"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { getRankings, getSeasons } from "@/lib/api";
import type { TeamRanking } from "@/lib/types";
import { EmptyState } from "@/components/ui/EmptyState";
import { TeamBadge } from "@/components/ui/TeamBadge";

type Conference = "all" | "East" | "West";

function signed(value: number, digits = 1): string {
  return `${value > 0 ? "+" : ""}${value.toFixed(digits)}`;
}

function trendLabel(trend: number): string {
  if (trend > 0) return `↑ ${trend}`;
  if (trend < 0) return `↓ ${Math.abs(trend)}`;
  return "—";
}

function rankClass(rank: number): string {
  if (rank === 1) return "bg-court text-white";
  if (rank <= 3) return "bg-league text-league-ink";
  return "bg-surface-muted text-muted";
}

function netClass(net: number): string {
  if (net > 0) return "text-positive";
  if (net < 0) return "text-signal";
  return "text-muted";
}

function trendClass(trend: number): string {
  if (trend > 0) return "text-positive";
  if (trend < 0) return "text-signal";
  return "text-muted";
}

function RankingsTable({ rows }: { rows: TeamRanking[] }) {
  return (
    <div className="hidden overflow-x-auto rounded-2xl border border-line bg-surface shadow-[var(--panel-shadow)] lg:block">
      <table className="w-full min-w-[860px] border-collapse text-[11.5px]">
        <thead>
          <tr className="border-b border-line bg-surface-muted/35 text-[11px] uppercase tracking-[0.12em] text-muted">
            <th scope="col" className="px-3 py-2.5 text-left font-bold">
              Rank
            </th>
            <th scope="col" className="px-3 py-2.5 text-left font-bold">
              Team
            </th>
            <th scope="col" className="px-2 py-2.5 text-right font-bold">
              W–L
            </th>
            <th scope="col" className="px-2 py-2.5 text-right font-bold">
              Net
            </th>
            <th scope="col" className="px-2 py-2.5 text-right font-bold">
              Off
            </th>
            <th scope="col" className="px-2 py-2.5 text-right font-bold">
              Def
            </th>
            <th scope="col" className="px-2 py-2.5 text-right font-bold">
              Pace
            </th>
            <th scope="col" className="px-2 py-2.5 text-right font-bold">
              L10
            </th>
            <th scope="col" className="px-2 py-2.5 text-right font-bold">
              Power
            </th>
            <th scope="col" className="px-3 py-2.5 text-right font-bold">
              Trend
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((row) => (
            <tr
              key={row.abbr}
              className="transition-colors hover:bg-surface-muted/35"
            >
              <td className="px-3 py-2">
                <span
                  className={`stat-value inline-flex h-6 min-w-6 items-center justify-center rounded px-1.5 text-[11px] ${rankClass(
                    row.rank
                  )}`}
                >
                  {row.rank}
                </span>
              </td>
              <td className="px-3 py-2">
                <Link
                  href={`/teams/${row.abbr}`}
                  className="flex min-w-0 items-center gap-2 font-semibold text-ink transition-colors hover:text-court"
                >
                  <TeamBadge abbr={row.abbr} size="xs" />
                  <span className="truncate">{row.name}</span>
                  <span className="text-[11px] font-bold uppercase tracking-[0.08em] text-muted">
                    {row.conference}
                  </span>
                </Link>
              </td>
              <td className="px-2 py-2 text-right tabular-nums text-ink">
                {row.wins}–{row.losses}
              </td>
              <td
                className={`px-2 py-2 text-right font-semibold tabular-nums ${netClass(
                  row.net_rating
                )}`}
              >
                {signed(row.net_rating)}
              </td>
              <td className="px-2 py-2 text-right tabular-nums text-muted">
                {row.off_rating.toFixed(1)}
              </td>
              <td className="px-2 py-2 text-right tabular-nums text-muted">
                {row.def_rating.toFixed(1)}
              </td>
              <td className="px-2 py-2 text-right tabular-nums text-muted">
                {row.pace.toFixed(1)}
              </td>
              <td className="px-2 py-2 text-right tabular-nums text-muted">
                {row.last10_wins}–{row.last10_losses}
              </td>
              <td className="px-2 py-2 text-right tabular-nums font-semibold text-ink">
                {row.power_score.toFixed(1)}
              </td>
              <td
                className={`px-3 py-2 text-right font-semibold tabular-nums ${trendClass(
                  row.trend
                )}`}
                title={`Season rank ${row.rank} · recent-form rank ${
                  row.rank - row.trend
                }`}
              >
                {trendLabel(row.trend)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RankingsCards({ rows }: { rows: TeamRanking[] }) {
  return (
    <ul className="flex flex-col gap-2.5 lg:hidden">
      {rows.map((row) => (
        <li key={row.abbr} className="panel p-3.5">
          <div className="flex items-center gap-3">
            <span
              className={`stat-value inline-flex h-7 min-w-7 shrink-0 items-center justify-center rounded px-1.5 text-[12px] ${rankClass(
                row.rank
              )}`}
            >
              {row.rank}
            </span>
            <TeamBadge abbr={row.abbr} size="sm" />
            <Link
              href={`/teams/${row.abbr}`}
              className="min-w-0 flex-1 rounded-md"
            >
              <span className="block truncate text-[13px] font-semibold text-ink">
                {row.name}
              </span>
              <span className="mt-0.5 block text-[11px] font-bold uppercase tracking-[0.08em] text-muted">
                {row.conference} · {row.wins}–{row.losses}
              </span>
            </Link>
            <div className="shrink-0 text-right">
              <p
                className={`stat-value text-[20px] leading-none ${netClass(
                  row.net_rating
                )}`}
              >
                {signed(row.net_rating)}
              </p>
              <p className="mt-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                Net
              </p>
            </div>
          </div>

          <dl className="mt-3 grid grid-cols-3 gap-x-3 gap-y-2 border-t border-line pt-2.5">
            {[
              { label: "Off", value: row.off_rating.toFixed(1) },
              { label: "Def", value: row.def_rating.toFixed(1) },
              { label: "Pace", value: row.pace.toFixed(1) },
              { label: "L10", value: `${row.last10_wins}–${row.last10_losses}` },
              { label: "Power", value: row.power_score.toFixed(1) },
              {
                label: "Trend",
                value: trendLabel(row.trend),
                tone: trendClass(row.trend),
              },
            ].map((stat) => (
              <div key={stat.label} className="min-w-0">
                <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                  {stat.label}
                </dt>
                <dd
                  className={`mt-0.5 text-[12px] font-semibold tabular-nums ${
                    stat.tone ?? "text-ink"
                  }`}
                >
                  {stat.value}
                </dd>
              </div>
            ))}
          </dl>
        </li>
      ))}
    </ul>
  );
}

function RankingsSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading rankings"
      aria-busy="true"
      className="rounded-2xl border border-line bg-surface p-4"
    >
      <div className="flex flex-col gap-2">
        {Array.from({ length: 10 }).map((_, index) => (
          <div key={index} className="skeleton h-9 w-full rounded-lg" />
        ))}
      </div>
    </div>
  );
}

export function RankingsView() {
  const [conference, setConference] = useState<Conference>("all");
  const [season, setSeason] = useState<number | undefined>(undefined);

  const seasonsQuery = useQuery({
    queryKey: ["seasons"],
    queryFn: getSeasons,
    staleTime: 10 * 60_000,
  });
  const rankingsQuery = useQuery({
    queryKey: ["rankings", season ?? "latest", conference],
    queryFn: () =>
      getRankings(season, conference === "all" ? undefined : conference),
    staleTime: 60_000,
  });

  const header = (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <p className="eyebrow">League table</p>
        <h1 className="font-display mt-3 text-[38px] font-black leading-[0.95] tracking-[-0.015em] text-ink sm:text-[46px]">
          Power rankings
        </h1>
        <p className="mt-2 max-w-2xl text-[12px] leading-relaxed text-muted">
          Net rating, recent form, strength of schedule, and win rate blended
          into one table. Advanced stats come from the box score when available.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div
          role="group"
          aria-label="Conference filter"
          className="inline-flex rounded-lg border border-line bg-surface p-0.5"
        >
          {(["all", "East", "West"] as const).map((item) => (
            <button
              key={item}
              type="button"
              aria-pressed={conference === item}
              onClick={() => setConference(item)}
              className={`tap min-h-9 rounded-md px-3 text-[12px] font-bold uppercase tracking-[0.08em] transition-colors ${
                conference === item
                  ? "bg-league text-league-ink"
                  : "text-muted hover:text-ink"
              }`}
            >
              {item === "all" ? "All" : item}
            </button>
          ))}
        </div>
        <label htmlFor="rankings-season" className="sr-only">
          Season
        </label>
        <select
          id="rankings-season"
          value={season ?? ""}
          onChange={(event) =>
            setSeason(event.target.value ? Number(event.target.value) : undefined)
          }
          className="control select-control"
        >
          <option value="">Latest season</option>
          {(seasonsQuery.data ?? []).map((item) => (
            <option key={item.season} value={String(item.season)}>
              {item.season}-{String(item.season + 1).slice(2)}
            </option>
          ))}
        </select>
      </div>
    </div>
  );

  if (rankingsQuery.isLoading) {
    return (
      <div className="mx-auto w-full max-w-[1440px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6">
        {header}
        <div className="mt-5">
          <RankingsSkeleton />
        </div>
      </div>
    );
  }

  if (rankingsQuery.isError) {
    return (
      <div className="mx-auto w-full max-w-[1440px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6">
        {header}
        <div className="mt-5">
          <EmptyState
            title="Rankings unavailable"
            description="The league table could not be loaded right now."
            action={
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => rankingsQuery.refetch()}
              >
                Try again
              </button>
            }
          />
        </div>
      </div>
    );
  }

  const rows = rankingsQuery.data ?? [];

  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[420px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35, ease: "easeOut" }}
        className="relative mx-auto w-full max-w-[1440px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6"
      >
        {header}
        <div className="mt-5">
          {rows.length === 0 ? (
            <EmptyState
              title="No completed games"
              description="Rankings appear after the season has final results."
            />
          ) : (
            <>
              <RankingsTable rows={rows} />
              <RankingsCards rows={rows} />
            </>
          )}
        </div>
        <p className="mt-3 text-[12px] leading-relaxed text-muted">
          Power score is a presentation ranking, not a win probability. Net,
          off, and def ratings are points per 100 possessions; pace is estimated
          possessions per game.
        </p>
      </motion.div>
    </div>
  );
}