"use client";

import { useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ApiError, priceParlay } from "@/lib/api";
import type {
  ParlayRequest,
  ParlayResponse,
  PlayerProps,
  PropLeg,
  PropsSlate,
} from "@/lib/types";
import {
  formatOdds,
  formatPercent,
  formatSignedPercent,
  parseDecimalOdds,
  sanitizeDecimalOdds,
  STAT_LABEL,
} from "@/lib/parlay";
import { TeamBadge } from "./ui/TeamBadge";

interface ParlaySlipProps {
  slate: PropsSlate | null;
  playersById: Map<number, PlayerProps>;
  legs: PropLeg[];
  invalidLegs: number;
  maxLegs: number;
  includeAvailability: boolean;
  onIncludeAvailabilityChange: (value: boolean) => void;
  odds: string;
  onOddsChange: (value: string) => void;
  onPatchLeg: (index: number, patch: Partial<PropLeg>) => void;
  onRemoveLeg: (index: number) => void;
  onClear: () => void;
}

function legProbability(
  leg: PropLeg,
  player: PlayerProps | undefined,
  includeAvailability: boolean
): number | null {
  const market = player?.markets[leg.stat];
  if (!market) return null;
  const line = market.lines.find(
    (option) => Math.abs(option.line - leg.line) < 1e-9
  );
  const conditional =
    leg.direction === "over"
      ? line?.over_probability ?? market.over_probability
      : line?.under_probability ?? market.under_probability;
  return includeAvailability
    ? conditional * (player?.play_probability ?? 1)
    : conditional;
}

/**
 * The parlay slip: leg editing, manual book odds, and joint pricing.
 *
 * Joint probability is the only value that requires the API's Monte Carlo
 * simulation. EV and Kelly are simple functions of that probability and the
 * current book price, so editing the odds updates them instantly without
 * another request. Legs live in the parent's URL state.
 */
export function ParlaySlip({
  slate,
  playersById,
  legs,
  invalidLegs,
  maxLegs,
  includeAvailability,
  onIncludeAvailabilityChange,
  odds,
  onOddsChange,
  onPatchLeg,
  onRemoveLeg,
  onClear,
}: ParlaySlipProps) {
  const [result, setResult] = useState<ParlayResponse | null>(null);
  const [pricedKey, setPricedKey] = useState<string | null>(null);
  const [attemptKey, setAttemptKey] = useState<string | null>(null);

  const currentKey = useMemo(
    () =>
      JSON.stringify({
        date: slate?.date ?? null,
        legs,
        availability: includeAvailability,
      }),
    [slate?.date, legs, includeAvailability]
  );

  const mutation = useMutation({
    mutationFn: ({
      request,
    }: {
      key: string;
      request: ParlayRequest;
    }) => priceParlay(request),
    onMutate: ({ key }) => {
      setAttemptKey(key);
    },
    onSuccess: (data, { key }) => {
      setResult(data);
      setPricedKey(key);
    },
  });

  const isPriced = result != null && pricedKey === currentKey;
  const pricedResult = isPriced ? result : null;
  const showError = mutation.isError && attemptKey === currentKey;
  const showLoading = mutation.isPending && attemptKey === currentKey;
  const oddsValue = parseDecimalOdds(odds);
  const joint = pricedResult?.joint_probability ?? null;
  const marketOdds =
    pricedResult?.book_odds_source === "market" ? pricedResult.book_odds : null;
  // A typed price wins; otherwise use the combined price of the matched book
  // lines that the backend just returned.
  const effectiveOdds = oddsValue ?? marketOdds;
  const fairOdds =
    joint != null && joint > 0
      ? pricedResult?.fair_decimal_odds ?? 1 / joint
      : null;
  const expectedValue =
    joint != null && effectiveOdds != null ? joint * effectiveOdds - 1 : null;
  const kelly =
    expectedValue != null && effectiveOdds != null
      ? Math.max(0, expectedValue / (effectiveOdds - 1))
      : null;
  const resultIsStale =
    result != null && pricedKey !== currentKey && legs.length > 0;

  const price = () => {
    if (!slate || legs.length === 0) return;
    mutation.mutate({
      key: currentKey,
      request: {
        legs,
        date: slate.date,
        include_availability: includeAvailability,
        book_odds: oddsValue ?? undefined,
      },
    });
  };

  const clear = () => {
    onClear();
    setResult(null);
    setPricedKey(null);
    mutation.reset();
  };

  return (
    <aside
      aria-label="Parlay slip"
      className="panel relative overflow-hidden"
    >
      <div
        className="absolute inset-x-0 top-0 h-[3px] bg-signal"
        aria-hidden="true"
      />

      <div className="p-4 pt-[1.15rem]">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex items-baseline gap-2">
              <h2 className="font-display text-[21px] font-semibold leading-none tracking-[-0.01em] text-ink">
                Parlay slip
              </h2>
              <span className="rounded-full border border-line bg-surface-muted/60 px-2 py-0.5 text-[10px] font-semibold tabular-nums text-muted">
                {legs.length}/{maxLegs}
              </span>
            </div>
            <p className="mt-1.5 text-[10.5px] leading-4 text-muted">
              Same-player markets are simulated together, so legs stay
              correlated.
            </p>
          </div>
          {legs.length > 0 && (
            <button
              type="button"
              onClick={clear}
              className="shrink-0 text-[10.5px] font-medium text-muted underline-offset-3 transition-colors hover:text-ink hover:underline"
            >
              Clear
            </button>
          )}
        </div>

        {invalidLegs > 0 && (
          <div className="mt-3 rounded-[9px] border border-amber-200/80 bg-amber-50/70 px-2.5 py-2 text-[10.5px] leading-4 text-amber-800 dark:border-amber-500/20 dark:bg-amber-500/5 dark:text-amber-300">
            {invalidLegs} saved {invalidLegs === 1 ? "leg is" : "legs are"} not on
            this slate and {invalidLegs === 1 ? "was" : "were"} ignored.
          </div>
        )}

        {legs.length === 0 ? (
          <div className="mt-3 rounded-[12px] border border-dashed border-line-strong bg-surface-muted/30 px-4 py-7 text-center">
            <p className="text-[12px] font-medium text-ink">No legs yet</p>
            <p className="mx-auto mt-1 max-w-[210px] text-[10.5px] leading-4 text-muted">
              Tap any market on the board to add it to the slip.
            </p>
          </div>
        ) : (
          <ul className="mt-3 flex flex-col gap-1.5">
            {legs.map((leg, index) => {
              const player = playersById.get(leg.player_id);
              const market = player?.markets[leg.stat];
              const probability = legProbability(
                leg,
                player,
                includeAvailability
              );
              const lineOptions = market
                ? [...new Set([...market.lines.map((l) => l.line), leg.line])].sort(
                    (a, b) => a - b
                  )
                : [leg.line];
              const bookPrice =
                market &&
                market.line_source === "book" &&
                market.book_line != null &&
                Math.abs(leg.line - market.book_line) < 1e-9
                  ? leg.direction === "over"
                    ? market.book_over_price
                    : market.book_under_price
                  : null;

              return (
                <li
                  key={`${leg.player_id}-${leg.stat}`}
                  className="rounded-[10px] border border-line bg-surface-muted/35 px-2.5 py-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-1.5">
                      <TeamBadge abbr={player?.team ?? "—"} size="xs" />
                      <div className="min-w-0">
                        <p className="truncate text-[11.5px] font-semibold leading-tight text-ink">
                          {player?.name ?? `Player ${leg.player_id}`}
                        </p>
                        <p className="mt-0.5 truncate text-[9.5px] text-muted">
                          {market?.label ?? STAT_LABEL[leg.stat]}
                          {player
                            ? ` · ${player.team} vs ${player.opponent}`
                            : ""}
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => onRemoveLeg(index)}
                      aria-label={`Remove ${player?.name ?? "leg"} ${STAT_LABEL[leg.stat]}`}
                      className="-mr-1 -mt-1 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[7px] text-muted transition-colors hover:bg-surface-muted hover:text-ink"
                    >
                      <svg
                        width="11"
                        height="11"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2.4"
                        strokeLinecap="round"
                        aria-hidden="true"
                      >
                        <path d="M18 6L6 18M6 6l12 12" />
                      </svg>
                    </button>
                  </div>

                  <div className="mt-2 flex items-center gap-1.5">
                    <div
                      role="group"
                      aria-label={`Direction for ${player?.name ?? "leg"}`}
                      className="inline-flex gap-0.5 rounded-[7px] border border-line bg-surface p-0.5"
                    >
                      {(["over", "under"] as const).map((direction) => {
                        const active = leg.direction === direction;
                        return (
                          <button
                            key={direction}
                            type="button"
                            onClick={() => onPatchLeg(index, { direction })}
                            aria-pressed={active}
                            className={`min-h-6 rounded-[5px] px-1.5 text-[9.5px] font-semibold uppercase tracking-[0.06em] transition-colors ${
                              active
                                ? "bg-ink text-canvas"
                                : "text-muted hover:text-ink"
                            }`}
                          >
                            {direction === "over" ? "Over" : "Under"}
                          </button>
                        );
                      })}
                    </div>

                    <select
                      value={leg.line}
                      onChange={(event) =>
                        onPatchLeg(index, { line: Number(event.target.value) })
                      }
                      aria-label={`Line for ${player?.name ?? "leg"} ${STAT_LABEL[leg.stat]}`}
                      className="control select-control min-h-7 w-[68px] px-1.5 text-[10.5px] font-medium tabular-nums"
                    >
                      {lineOptions.map((line) => (
                        <option key={line} value={line}>
                          {line}
                        </option>
                      ))}
                    </select>

                    <span className="ml-auto text-[10.5px] font-semibold tabular-nums text-ink">
                      {probability != null ? formatPercent(probability) : "—"}
                      {bookPrice != null && (
                        <span className="ml-1 font-medium text-muted">
                          @{bookPrice.toFixed(2)}
                        </span>
                      )}
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        {legs.length >= maxLegs && (
          <p className="mt-2 text-[10px] leading-4 text-muted">
            Your plan allows {maxLegs} {maxLegs === 1 ? "leg" : "legs"}. Remove
            one to add another market.
          </p>
        )}

        <div className="mt-4 border-t border-line pt-3">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-[11px] font-medium text-ink">
                Count DNPs as losses
              </p>
              <p className="mt-0.5 text-[9.5px] leading-4 text-muted">
                A player who doesn&apos;t appear loses every leg.
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={includeAvailability}
              aria-label="Count did-not-play as a loss"
              onClick={() =>
                onIncludeAvailabilityChange(!includeAvailability)
              }
              className={`relative mt-0.5 inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
                includeAvailability ? "bg-signal" : "bg-line-strong"
              }`}
            >
              <span
                className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-transform ${
                  includeAvailability ? "translate-x-[18px]" : "translate-x-[3px]"
                }`}
              />
            </button>
          </div>

          <label
            htmlFor="parlay-book-odds"
            className="mt-3 block text-[10px] font-semibold uppercase tracking-[0.12em] text-muted"
          >
            Book odds · decimal
          </label>
          <div className="mt-1 flex items-center gap-2">
            <input
              id="parlay-book-odds"
              type="text"
              inputMode="decimal"
              autoComplete="off"
              value={odds}
              onChange={(event) =>
                onOddsChange(sanitizeDecimalOdds(event.target.value))
              }
              placeholder="e.g. 3.40"
              aria-describedby="parlay-book-odds-hint"
              className="control w-full tabular-nums"
            />
            {oddsValue != null && (
              <span className="shrink-0 text-[10px] text-muted">
                {formatSignedPercent(oddsValue - 1, 0)} implied
              </span>
            )}
          </div>
          {pricedResult?.book_odds_source === "market" && marketOdds != null && (
            <p className="mt-1 text-[9.5px] leading-4 text-muted">
              Matched book: {formatOdds(marketOdds)} at{" "}
              {pricedResult.bookmaker ?? "one sportsbook"}.
            </p>
          )}
          <p
            id="parlay-book-odds-hint"
            className="mt-1 text-[9.5px] leading-4 text-muted"
          >
            {odds === "" || oddsValue != null
              ? "Optional. Leave blank to use the combined price of the matched book lines; probabilities stay model-derived."
              : "Enter decimal odds above 1.00."}
          </p>

          <button
            type="button"
            onClick={price}
            disabled={!slate || legs.length === 0 || mutation.isPending}
            className="mt-3 flex min-h-10 w-full items-center justify-center gap-2 rounded-[10px] bg-ink px-3 text-[12px] font-semibold text-canvas transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {mutation.isPending
              ? "Simulating…"
              : isPriced
                ? "Reprice parlay"
                : "Price parlay"}
            {!mutation.isPending && (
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
            )}
          </button>

          {showError && (
            <div className="mt-2.5 rounded-[9px] border border-red-200/80 bg-red-50/70 px-2.5 py-2 dark:border-red-500/20 dark:bg-red-500/5">
              <p className="text-[10.5px] leading-4 text-red-800 dark:text-red-300">
                {mutation.error instanceof ApiError
                  ? mutation.error.message
                  : "Could not price this parlay. Try again."}
              </p>
            </div>
          )}

          {resultIsStale && (
            <p className="mt-2 text-[10px] leading-4 text-muted">
              Legs changed since the last simulation — reprice to update the
              joint probability.
            </p>
          )}
        </div>

        <div aria-live="polite" className="mt-3 border-t border-line pt-3">
          {showLoading ? (
            <div className="flex flex-col gap-2">
              <div className="skeleton h-2.5 w-24 rounded" />
              <div className="skeleton h-8 w-20 rounded" />
              <div className="skeleton h-10 w-full rounded-[9px]" />
            </div>
          ) : pricedResult ? (
            <>
              <div className="flex items-end justify-between gap-3">
                <div>
                  <p className="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-muted">
                    Joint probability
                  </p>
                  <p className="mt-1 font-display text-[34px] font-semibold leading-none tracking-[-0.01em] tabular-nums text-ink">
                    {formatPercent(pricedResult.joint_probability)}
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-muted">
                    Fair odds
                  </p>
                  <p className="mt-1 font-display text-[20px] font-semibold leading-none tabular-nums text-ink">
                    {fairOdds != null ? formatOdds(fairOdds) : "—"}
                  </p>
                </div>
              </div>

              <div className="mt-3 grid grid-cols-2 gap-1.5">
                <div className="rounded-[9px] border border-line bg-surface-muted/40 px-2.5 py-2">
                  <p className="text-[9px] font-semibold uppercase tracking-[0.1em] text-muted">
                    EV @ book
                  </p>
                  <p
                    className={`mt-1 font-display text-[17px] font-semibold leading-none tabular-nums ${
                      expectedValue == null
                        ? "text-muted"
                        : expectedValue >= 0
                          ? "text-emerald-700 dark:text-emerald-300"
                          : "text-red-700 dark:text-red-300"
                    }`}
                  >
                    {expectedValue != null
                      ? formatSignedPercent(expectedValue)
                      : "—"}
                  </p>
                </div>
                <div className="rounded-[9px] border border-line bg-surface-muted/40 px-2.5 py-2">
                  <p className="text-[9px] font-semibold uppercase tracking-[0.1em] text-muted">
                    Full Kelly
                  </p>
                  <p className="mt-1 font-display text-[17px] font-semibold leading-none tabular-nums text-ink">
                    {kelly != null ? formatPercent(kelly) : "—"}
                  </p>
                </div>
              </div>

              <p className="mt-2 text-[9.5px] leading-4 text-muted">
                {pricedResult.draws.toLocaleString()} simulated games
                {includeAvailability
                  ? " with DNPs counted as losses"
                  : " assuming every player appears"}
                . Model {pricedResult.model_version}.
              </p>
            </>
          ) : (
            !showError && (
              <p className="text-[10.5px] leading-4 text-muted">
                Price the slip to see joint probability, fair odds, and EV.
              </p>
            )
          )}
        </div>
      </div>
    </aside>
  );
}
