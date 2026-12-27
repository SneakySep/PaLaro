"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import { useQuery } from "@tanstack/react-query";
import { getTeams } from "@/lib/api";
import { teamColor } from "@/lib/teamColors";
import { TeamBadge } from "./ui/TeamBadge";
import { SectionHeader } from "./ui/SectionHeader";
import { EmptyState } from "./ui/EmptyState";

/** Full league directory: every team, searchable by name or abbreviation. */
export function TeamDirectory() {
  const [query, setQuery] = useState("");
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: getTeams });

  const teams = useMemo(() => teamsQuery.data ?? [], [teamsQuery.data]);
  const filtered = useMemo(() => {
    const search = query.trim().toLowerCase();
    if (!search) return teams;
    return teams.filter(
      (team) =>
        team.name.toLowerCase().includes(search) ||
        team.abbr.toLowerCase().includes(search)
    );
  }, [teams, query]);

  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[420px] overflow-hidden">
        <div className="court-lines" />
      </div>

      <motion.main
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35, ease: "easeOut" }}
        className="relative mx-auto w-full max-w-[1440px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6"
      >
        <SectionHeader
          eyebrow="League directory"
          title="Teams"
          description={
            teamsQuery.isSuccess
              ? query
                ? `${filtered.length} of ${teams.length} teams match your search.`
                : `All ${teams.length} franchises, from Atlanta to Washington.`
              : "Every franchise in the league."
          }
          action={
            <div className="relative w-full sm:w-72">
              <svg
                width="15"
                height="15"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                aria-hidden="true"
              >
                <circle cx="11" cy="11" r="7" />
                <path d="M21 21l-4.3-4.3" />
              </svg>
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search teams…"
                aria-label="Search teams"
                className="control control-search w-full"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  aria-label="Clear search"
                  className="tap-square absolute right-1 top-1/2 inline-flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-md text-muted transition-colors hover:bg-surface-muted hover:text-ink"
                >
                  <svg
                    width="12"
                    height="12"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    aria-hidden="true"
                  >
                    <path d="M18 6L6 18M6 6l12 12" />
                  </svg>
                </button>
              )}
            </div>
          }
        />

        {teamsQuery.isLoading && (
          <div
            role="status"
            aria-label="Loading teams"
            aria-busy="true"
            className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
          >
            {Array.from({ length: 12 }).map((_, i) => (
              <div key={i} className="panel flex h-[104px] items-center gap-3 p-4">
                <div className="skeleton h-[64px] w-[64px] shrink-0 rounded-xl" />
                <div className="flex-1">
                  <div className="skeleton h-4 w-28 rounded" />
                  <div className="skeleton mt-2 h-2.5 w-12 rounded" />
                </div>
              </div>
            ))}
          </div>
        )}

        {teamsQuery.isError && (
          <EmptyState
            className="mt-7"
            title="Team directory unavailable"
            description="We couldn't load the team directory. Check your connection and try again."
            action={
              <button
                type="button"
                onClick={() => teamsQuery.refetch()}
                className="btn btn-primary"
              >
                Try again
              </button>
            }
          />
        )}

        {teamsQuery.isSuccess && filtered.length > 0 && (
          <div className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {filtered.map((team) => (
              <Link
                key={team.abbr}
                href={`/teams/${team.abbr}`}
                className="panel panel-hover group relative flex h-full min-h-[104px] items-center gap-3 overflow-hidden p-4"
              >
                <span
                  className="absolute inset-x-0 top-0 h-[3px]"
                  style={{ backgroundColor: teamColor(team.abbr).primary }}
                  aria-hidden="true"
                />
                <span className="inline-flex shrink-0 transition-transform duration-200 group-hover:-translate-y-0.5">
                  <TeamBadge abbr={team.abbr} size="lg" />
                </span>
                <span className="min-w-0">
                  <span className="font-display block text-[18px] font-extrabold leading-[1.05] tracking-[-0.01em] text-ink">
                    {team.name}
                  </span>
                  <span className="mt-1.5 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
                    {team.abbr}
                    <span aria-hidden="true">·</span>
                    <span className="text-court">View</span>
                  </span>
                </span>
              </Link>
            ))}
          </div>
        )}

        {teamsQuery.isSuccess && filtered.length === 0 && (
          <EmptyState
            className="mt-7"
            title="No teams match that search"
            description={`We couldn't find a franchise for “${query}”. Try an abbreviation like BOS or a city name.`}
            action={
              <button
                type="button"
                onClick={() => setQuery("")}
                className="btn btn-primary"
              >
                Clear search
              </button>
            }
          />
        )}

        <footer className="mt-12 border-t border-line pt-6">
          <p className="text-[12px] text-muted">
            Team logos are property of their respective NBA teams.
          </p>
        </footer>
      </motion.main>
    </div>
  );
}
