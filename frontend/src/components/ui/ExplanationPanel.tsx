"use client";

import { useId, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import type { Contribution } from "@/lib/types";

interface ExplanationPanelProps {
  contributions: Contribution[];
  homeTeam: string;
  awayTeam: string;
}

const COLLAPSED_COUNT = 6;

function formatValue(value: number | null): string | null {
  if (value == null || !Number.isFinite(value)) return null;
  if (Number.isInteger(value)) return String(value);
  return value.toFixed(Math.abs(value) >= 10 ? 1 : 2);
}

/**
 * "Why this prediction" — the features that moved the number, largest first.
 *
 * Impact is in probability points. Positive favors the home team, so the bar
 * grows right for home and left for away, which makes the direction readable
 * without reading the sign.
 */
export function ExplanationPanel({
  contributions,
  homeTeam,
  awayTeam,
}: ExplanationPanelProps) {
  const [open, setOpen] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const contentId = useId();

  if (!contributions || contributions.length === 0) return null;

  const sorted = [...contributions].sort(
    (a, b) => Math.abs(b.impact) - Math.abs(a.impact)
  );
  const maxAbs = Math.max(...sorted.map((c) => Math.abs(c.impact)), 0.001);
  const visible = showAll ? sorted : sorted.slice(0, COLLAPSED_COUNT);
  const hiddenCount = sorted.length - visible.length;

  return (
    <div className="mt-4 border-t border-line pt-2.5">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls={contentId}
        className="group flex min-h-11 w-full items-center justify-between rounded-md text-[12.5px] font-medium text-muted transition-colors hover:text-ink"
      >
        <span>Why this prediction</span>
        <span
          className={`inline-flex h-5 w-5 items-center justify-center rounded-full border border-line bg-surface text-muted transition-all group-hover:border-line-strong ${
            open ? "rotate-180" : ""
          }`}
          aria-hidden="true"
        >
          <svg
            width="11"
            height="11"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M6 9l6 6 6-6" />
          </svg>
        </span>
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            id={contentId}
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="overflow-hidden"
          >
            <div className="pt-3">
              <div className="mb-2 flex items-center justify-between text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                <span>{homeTeam} favored</span>
                <span>{awayTeam} favored</span>
              </div>

              <ul className="flex flex-col gap-2">
                {visible.map((c) => {
                  const pct = (Math.abs(c.impact) / maxAbs) * 50;
                  const favorsHome = c.impact > 0;
                  const formattedValue = formatValue(c.value);
                  return (
                    <li
                      key={c.feature}
                      className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-2.5"
                    >
                      <span className="flex items-baseline justify-between gap-2 text-[12px] text-muted sm:w-[48%] sm:shrink-0 sm:justify-start sm:gap-1">
                        <span className="min-w-0 truncate">{c.label}</span>
                        {formattedValue != null && (
                          <span className="shrink-0 tabular-nums text-ink">
                            {formattedValue}
                          </span>
                        )}
                      </span>
                      <div className="flex items-center gap-2.5 sm:flex-1">
                        <div className="relative flex h-3.5 flex-1 items-center overflow-hidden rounded-full bg-surface-muted/70">
                          <div className="absolute inset-y-0 left-1/2 w-px bg-line-strong" />
                          <div
                            className={`absolute top-1/2 h-2 -translate-y-1/2 rounded-full ${
                              favorsHome
                                ? "left-1/2 bg-positive/80"
                                : "right-1/2 bg-signal/75"
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="w-12 shrink-0 text-right font-display text-[12px] font-semibold tabular-nums text-muted">
                          {c.impact > 0 ? "+" : ""}
                          {(c.impact * 100).toFixed(1)}
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ul>

              {sorted.length > COLLAPSED_COUNT && (
                <button
                  type="button"
                  onClick={() => setShowAll((v) => !v)}
                  className="mt-2.5 inline-flex min-h-9 items-center text-[11.5px] font-semibold text-court hover:underline"
                >
                  {showAll
                    ? "Show top factors only"
                    : `Show all ${sorted.length} factors`}
                </button>
              )}
              {hiddenCount > 0 && !showAll && (
                <span className="sr-only">{hiddenCount} more factors</span>
              )}

              <p className="mt-3 text-[11px] leading-relaxed text-muted">
                Probability points contributed by each feature (tree SHAP). The
                model&apos;s baseline is the average home-win rate across
                training data.
              </p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
