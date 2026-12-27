import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MarketLinesPanel } from "@/components/game-detail/MarketLinesPanel";
import type { GameMarkets } from "@/lib/types";

const bestQuote = {
  sportsbook: "DraftKings",
  line: null,
  price: 1.85,
  implied_probability: 0.54,
  ev: 0.18,
  captured_at: "2026-12-27T00:00:00Z",
};

const markets: GameMarkets = {
  model_version: "1.2.0",
  trained_through: "2026-12-20",
  generated_at: "2026-12-27T00:00:00Z",
  margin: 3.5,
  total: 228.5,
  groups: [
    {
      market: "moneyline",
      label: "Moneyline",
      model_line: null,
      sides: [
        {
          side: "home",
          label: "Celtics",
          model_line: null,
          model_probability: 0.64,
          fair_decimal: 1.56,
          quotes: [
            bestQuote,
            {
              ...bestQuote,
              sportsbook: "FanDuel",
              price: 1.72,
              ev: 0.09,
            },
          ],
          best: bestQuote,
        },
        {
          side: "away",
          label: "Lakers",
          model_line: null,
          model_probability: 0.36,
          fair_decimal: 2.78,
          quotes: [],
          best: null,
        },
      ],
    },
    {
      market: "spread",
      label: "Spread",
      model_line: -3.5,
      sides: [
        {
          side: "home",
          label: "Celtics -3.5",
          model_line: -3.5,
          model_probability: 0.55,
          fair_decimal: null,
          quotes: [],
          best: null,
        },
      ],
    },
  ],
  team_suggestions: [
    {
      market: "moneyline",
      label: "Moneyline",
      side: "home",
      side_label: "Celtics",
      line: null,
      model_probability: 0.64,
      book_price: 1.85,
      bookmaker: "DraftKings",
      ev: 0.18,
      reason: "Model edge over the market price.",
    },
  ],
};

describe("MarketLinesPanel", () => {
  it("renders team leans, model edges, and sportsbook quotes", () => {
    render(<MarketLinesPanel markets={markets} />);

    expect(screen.getByText("Team leans")).toBeInTheDocument();
    expect(
      screen.getByText(/Model edge over the market price\./)
    ).toBeInTheDocument();
    expect(screen.getAllByText("Moneyline")).toHaveLength(2);
    expect(screen.getByText("Spread")).toBeInTheDocument();

    expect(screen.getByText("64.0%")).toBeInTheDocument();
    expect(screen.getByText("1.56")).toBeInTheDocument();
    expect(screen.getByText("36.0%")).toBeInTheDocument();
    expect(screen.getByText("2.78")).toBeInTheDocument();
    expect(screen.getByText("Model -3.5")).toBeInTheDocument();

    expect(
      screen.getAllByRole("columnheader", { name: "DraftKings" })
    ).toHaveLength(2);
    expect(
      screen.getAllByRole("columnheader", { name: "FanDuel" })
    ).toHaveLength(2);
    const valueQuote = screen.getByText("1.85").closest("td");
    expect(valueQuote).toHaveClass("bg-court-soft/60");
    expect(valueQuote).toHaveTextContent("+18.0%");
    expect(
      screen.getByText(
        /Model projections and market comparisons are informational/
      )
    ).toBeInTheDocument();
  });

  it("explains when there are no positive-EV team leans", () => {
    render(
      <MarketLinesPanel markets={{ ...markets, team_suggestions: [] }} />
    );
    expect(
      screen.getByText(/No positive-EV team leans right now/)
    ).toBeInTheDocument();
  });
});
