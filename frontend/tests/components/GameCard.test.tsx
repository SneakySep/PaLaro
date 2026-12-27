import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GameCard } from "@/components/GameCard";
import type { Game } from "@/lib/types";

const baseGame: Game = {
  game_id: "nba_20260115_lal_bos",
  date: "2026-01-15",
  home_team: "BOS",
  away_team: "LAL",
  home_points: null,
  away_points: null,
  status: "scheduled",
  season: 2025,
};

describe("GameCard", () => {
  it("shows scores and marks the winner for a final game", () => {
    render(
      <GameCard
        game={{
          ...baseGame,
          status: "final",
          home_points: 112,
          away_points: 105,
        }}
      />
    );

    expect(screen.getByText("Final")).toBeInTheDocument();
    expect(screen.getByText("Celtics")).toBeInTheDocument();
    expect(screen.getByText("Lakers")).toBeInTheDocument();
    expect(screen.getByText("112")).toHaveClass("text-ink");
    expect(screen.getByText("105")).toHaveClass("text-muted");
  });

  it("renders a scheduled game without scores", () => {
    render(<GameCard game={baseGame} />);
    expect(screen.getByText("scheduled")).toBeInTheDocument();
    expect(screen.queryByText("112")).not.toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it("highlights live games", () => {
    render(<GameCard game={{ ...baseGame, status: "live" }} />);
    expect(screen.getByText("live")).toHaveClass("text-signal");
  });
});
