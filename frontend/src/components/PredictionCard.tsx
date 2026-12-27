"use client";

import Link from "next/link";
import type { UpcomingPrediction } from "@/lib/types";
import { teamColor } from "@/lib/teamColors";
import { ExplanationPanel } from "./ui/ExplanationPanel";
import { TeamBadge } from "./ui/TeamBadge";
import { WinProbabilityBar } from "./ui/WinProbabilityBar";

interface PredictionCardProps {
  prediction: UpcomingPrediction;
  /** Last game date the model was trained on, used for the footer. */
  trainedThrough?: string | null;
  /** Wide broadcast strip for the first matchup on the slate. */
  featured?: boolean;
}

function formatDate(iso: string): string {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

function parseTrainedAt(value?: string | null): Date | null {
  if (!value) return null;
  // The API returns an ISO date for the data cutoff; accept the compact
  // `YYYYMMDDHHMMSS` build timestamp too for older artifacts.
  if (/^\d{14}$/.test(value)) {
    const year = Number(value.slice(0, 4));
    const month = Number(value.slice(4, 6)) - 1;
    const day = Number(value.slice(6, 8));
    const hours = Number(value.slice(8, 10));
    const minutes = Number(value.slice(10, 12));
    const seconds = Number(value.slice(12, 14));
    const date = new Date(year, month, day, hours, minutes, seconds);
    return Number.isNaN(date.getTime()) ? null : date;
  }
  // Parse a bare cutoff date at local noon so the calendar day never shifts
  // backwards in western timezones.
  const date = new Date(
    /^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T12:00:00` : value
  );
  return Number.isNaN(date.getTime()) ? null : date;
}

function getModelFooter(trainedThrough?: string | null) {
  const trainedDate = parseTrainedAt(trainedThrough);
  const trainedLabel = trainedDate
    ? trainedDate.toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
      })
    : null;
  return { trainedDate, trainedLabel };
}

function TeamIdentity({
  abbr,
  name,
  align = "start",
  size = "lg",
}: {
  abbr: string;
  name: string;
  align?: "start" | "end";
  size?: "lg" | "xl";
}) {
  const alignClass = align === "end" ? "items-end text-right" : "items-start";
  return (
    <Link
      href={`/teams/${abbr}`}
      className={`group/team flex min-w-0 flex-col ${alignClass} gap-2 rounded-lg`}
      aria-label={`View ${name}`}
    >
      <span className="inline-flex rounded-[14px] transition-transform duration-200 group-hover/team:-translate-y-0.5">
        <TeamBadge abbr={abbr} size={size} />
      </span>
      <span className={`flex min-w-0 flex-col gap-0.5 ${alignClass}`}>
        <span
          className={`font-display font-extrabold leading-none tracking-[-0.01em] text-ink ${
            size === "xl" ? "text-[36px] sm:text-[44px]" : "text-[24px]"
          }`}
        >
          {abbr}
        </span>
        <span className="truncate text-[12px] text-muted">{name}</span>
      </span>
    </Link>
  );
}

function FeaturedPrediction({
  prediction,
  trainedThrough,
}: Omit<PredictionCardProps, "featured">) {
  const {
    home_team,
    away_team,
    home_win_prob,
    game_date,
    model_version,
    explanations,
  } = prediction;
  const home = teamColor(home_team);
  const away = teamColor(away_team);
  const favored = home_win_prob >= 0.5 ? home_team : away_team;
  const favoredColor = teamColor(favored);
  const { trainedLabel } = getModelFooter(trainedThrough);

  return (
    <article
      aria-label={`${away.name} at ${home.name}`}
      className="panel relative overflow-hidden"
    >
      <div
        className="absolute inset-x-0 top-0 h-1"
        style={{
          background: `linear-gradient(to right, ${away.primary} 0%, ${away.primary} 50%, ${home.primary} 50%, ${home.primary} 100%)`,
        }}
        aria-hidden="true"
      />

      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-muted/40 px-5 py-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="rounded-sm bg-league px-2 py-1 font-display text-[11px] font-bold uppercase tracking-[0.14em] text-league-ink">
            Featured matchup
          </span>
          <span className="text-[12px] font-bold uppercase tracking-[0.12em] text-muted">
            {formatDate(game_date)}
          </span>
        </div>
        <span className="inline-flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-[0.1em] text-muted">
          <span
            className="h-1.5 w-1.5 rounded-full"
            style={{ backgroundColor: favoredColor.primary }}
            aria-hidden="true"
          />
          <span className="text-ink">{favored}</span>
          favored
        </span>
      </div>

      <div className="grid gap-6 px-5 py-5 sm:px-6 sm:py-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:items-center lg:gap-10">
        <div className="grid grid-cols-[1fr_auto_1fr] items-start gap-3 sm:gap-5">
          <TeamIdentity abbr={away_team} name={away.name} size="xl" />
          <span className="pt-7 font-display text-[12px] font-bold uppercase tracking-[0.16em] text-muted">
            at
          </span>
          <TeamIdentity
            abbr={home_team}
            name={home.name}
            align="end"
            size="xl"
          />
        </div>

        <div>
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <span className="text-[12px] font-bold uppercase tracking-[0.12em] text-muted">
              Win probability
            </span>
            <span className="text-[11px] font-medium text-muted">
              Away / Home
            </span>
          </div>
          <WinProbabilityBar
            homeProb={home_win_prob}
            homeTeam={home_team}
            awayTeam={away_team}
          />
        </div>
      </div>

      <div className="px-5 pb-5 sm:px-6 sm:pb-6">
        <ExplanationPanel
          contributions={explanations}
          homeTeam={home_team}
          awayTeam={away_team}
        />

        <div className="mt-3.5 flex flex-col gap-1 border-t border-line pt-3 text-[11.5px] text-muted sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-2">
          <span className="flex flex-col gap-0.5 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-2 sm:gap-y-0.5 xl:gap-x-1.5">
            <span className="whitespace-nowrap font-medium text-ink">
              Model {model_version}
            </span>
            <span className="hidden xl:inline" aria-hidden="true">
              ·
            </span>
            <span className="whitespace-nowrap">
              {trainedLabel ? `Data through ${trainedLabel}` : "Model details"}
            </span>
          </span>
          <span>Probabilistic estimate, not a guarantee.</span>
        </div>
      </div>
    </article>
  );
}

/**
 * A single upcoming matchup, styled like a broadcast matchup tile.
 *
 * The probability is the focal number; team colors are confined to a thin
 * split edge and the badges so the card still reads as neutral chrome.
 */
export function PredictionCard({
  prediction,
  trainedThrough,
  featured = false,
}: PredictionCardProps) {
  if (featured) {
    return (
      <FeaturedPrediction
        prediction={prediction}
        trainedThrough={trainedThrough}
      />
    );
  }

  const {
    home_team,
    away_team,
    home_win_prob,
    game_date,
    explanations,
  } = prediction;
  const home = teamColor(home_team);
  const away = teamColor(away_team);
  const favored = home_win_prob >= 0.5 ? home_team : away_team;
  const favoredColor = teamColor(favored);
  const { trainedLabel } = getModelFooter(trainedThrough);

  return (
    <article
      aria-label={`${away.name} at ${home.name}`}
      className="panel panel-hover relative overflow-hidden"
    >
      {/* Team-colored edge, so a card is identifiable before reading it. */}
      <div
        className="absolute inset-x-0 top-0 h-[3px]"
        style={{
          background: `linear-gradient(to right, ${away.primary} 0%, ${away.primary} 50%, ${home.primary} 50%, ${home.primary} 100%)`,
        }}
        aria-hidden="true"
      />

      <div className="flex items-center justify-between gap-2 border-b border-line bg-surface-muted/40 px-4 py-2.5">
        <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
          {formatDate(game_date)}
        </span>
        <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.1em] text-muted">
          <span
            className="h-1.5 w-1.5 rounded-full"
            style={{ backgroundColor: favoredColor.primary }}
            aria-hidden="true"
          />
          <span className="text-ink">{favored}</span>
          favored
        </span>
      </div>

      <div className="px-4 pb-4 pt-4">
        <div className="grid grid-cols-[1fr_auto_1fr] items-start gap-2">
          <TeamIdentity abbr={away_team} name={away.name} />
          <span className="pt-5 font-display text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
            at
          </span>
          <TeamIdentity abbr={home_team} name={home.name} align="end" />
        </div>

        <div className="mt-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
              Win probability
            </span>
            <span className="text-[11px] font-medium text-muted">
              Away / Home
            </span>
          </div>
          <WinProbabilityBar
            homeProb={home_win_prob}
            homeTeam={home_team}
            awayTeam={away_team}
          />
        </div>

        <ExplanationPanel
          contributions={explanations}
          homeTeam={home_team}
          awayTeam={away_team}
        />

        <div className="mt-3.5 flex items-center justify-between gap-3 border-t border-line pt-3">
          <span className="text-[12px] font-medium text-muted">
            Model forecast
          </span>
          <span className="inline-flex items-center gap-1.5 truncate text-[12px] text-muted">
            <svg
              width="12"
              height="12"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <circle cx="12" cy="12" r="9" />
              <path d="M12 11v5M12 8h.01" />
            </svg>
            {trainedLabel ? `Data through ${trainedLabel}` : "Model details"}
          </span>
        </div>
      </div>
    </article>
  );
}
