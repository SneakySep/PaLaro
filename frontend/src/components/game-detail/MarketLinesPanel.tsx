"use client";

import { useMemo } from "react";
import type {
  GameMarkets,
  MarketGroup,
  MarketSide,
  TeamSuggestion,
} from "@/lib/types";
import { formatPercent } from "@/lib/parlay";
import { formatEv, formatMarketLine } from "./formatters";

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

export function MarketLinesPanel({ markets }: { markets: GameMarkets }) {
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
