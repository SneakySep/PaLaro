import type { ReactElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GameDetailDrawer } from "@/components/GameDetailDrawer";
import { ApiError, getGameDetail, getProps } from "@/lib/api";
import type { Game, GameBoxPlayer, GameDetail } from "@/lib/types";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    getGameDetail: vi.fn(),
    getProps: vi.fn(),
    getPlayerRecent: vi.fn(),
  };
});

vi.mock("@/components/auth/AuthProvider", () => ({
  useAuth: () => ({ user: { plan: { features: { props: true } } } }),
}));

function boxPlayer(
  overrides: Partial<GameBoxPlayer> & Pick<GameBoxPlayer, "player_id" | "name">
): GameBoxPlayer {
  return {
    did_play: true,
    minutes: 30,
    points: 10,
    rebounds: 5,
    assists: 3,
    steals: 1,
    blocks: 0,
    turnovers: 1,
    personal_fouls: 2,
    fg_made: 4,
    fg_att: 9,
    fg3_made: 1,
    fg3_att: 3,
    ft_made: 1,
    ft_att: 2,
    pra: 18,
    ...overrides,
  };
}

const finalGame: Game = {
  game_id: "nba_20260115_lal_bos",
  date: "2026-01-15",
  home_team: "BOS",
  away_team: "LAL",
  home_points: 112,
  away_points: 105,
  status: "final",
  season: 2025,
};

const finalDetail: GameDetail = {
  ...finalGame,
  home_name: "Boston Celtics",
  away_name: "Los Angeles Lakers",
  box_score: {
    away: [
      boxPlayer({
        player_id: 1,
        name: "LeBron James",
        minutes: 35.5,
        points: 28,
        rebounds: 8,
        assists: 7,
        fg_made: 10,
        fg_att: 18,
        fg3_made: 3,
        fg3_att: 7,
        ft_made: 5,
        ft_att: 6,
        pra: 43,
      }),
      boxPlayer({ player_id: 2, name: "Bench Guard", did_play: false }),
    ],
    home: [
      boxPlayer({
        player_id: 3,
        name: "Jayson Tatum",
        minutes: 36,
        points: 31,
        rebounds: 9,
        assists: 4,
        pra: 44,
      }),
    ],
  },
  markets: null,
};

const scheduledGame: Game = {
  game_id: "nba_20260120_lal_bos",
  date: "2026-01-20",
  home_team: "BOS",
  away_team: "LAL",
  home_points: null,
  away_points: null,
  status: "scheduled",
  season: 2025,
};

function renderWithQuery(ui: ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
  );
}

describe("GameDetailDrawer", () => {
  beforeEach(() => {
    vi.mocked(getGameDetail).mockReset();
    vi.mocked(getProps).mockReset();
  });

  it("renders a final box score with expandable rows, DNP toggle, and team tabs", async () => {
    vi.mocked(getGameDetail).mockResolvedValue(finalDetail);
    const onClose = vi.fn();
    renderWithQuery(<GameDetailDrawer game={finalGame} onClose={onClose} />);

    expect(await screen.findByText("LeBron James")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: "Los Angeles Lakers at Boston Celtics",
      })
    ).toBeInTheDocument();
    expect(screen.queryByText("Bench Guard")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "LeBron James" }));
    expect(screen.getByRole("button", { name: "LeBron James" })).toHaveAttribute(
      "aria-expanded",
      "true"
    );
    expect(screen.getByText("10-18")).toBeInTheDocument();
    expect(screen.getByText("43")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Show 1 player who did not play" })
    );
    expect(screen.getByText("Bench Guard")).toBeInTheDocument();
    expect(screen.getByText("DNP")).toBeInTheDocument();

    const homeTab = screen.getByRole("tab", { name: "BOS" });
    fireEvent.click(homeTab);
    expect(screen.getByText("Jayson Tatum")).toBeInTheDocument();
    expect(screen.queryByText("LeBron James")).not.toBeInTheDocument();

    fireEvent.keyDown(homeTab, { key: "ArrowLeft" });
    expect(screen.getByText("LeBron James")).toBeInTheDocument();

    expect(screen.getByText("Winner").parentElement).toHaveTextContent(
      "Boston Celtics"
    );
    expect(screen.getByText("Margin").parentElement).toHaveTextContent(
      "7 pts"
    );
    expect(screen.getByText("2025-26")).toBeInTheDocument();
    expect(screen.getByText(finalGame.game_id)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("shows an error with retry when the detail request fails", async () => {
    vi.mocked(getGameDetail)
      .mockRejectedValueOnce(new ApiError(500, "Box score offline"))
      .mockResolvedValueOnce(finalDetail);
    renderWithQuery(
      <GameDetailDrawer game={finalGame} onClose={() => {}} />
    );

    expect(await screen.findByText("Box score unavailable")).toBeInTheDocument();
    expect(screen.getByText("Box score offline")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("LeBron James")).toBeInTheDocument();
    expect(getGameDetail).toHaveBeenCalledTimes(2);
  });

  it("renders projections and morning market state for scheduled games", async () => {
    vi.mocked(getGameDetail).mockResolvedValue({
      ...finalDetail,
      ...scheduledGame,
      home_points: null,
      away_points: null,
      box_score: null,
      markets: null,
    });
    vi.mocked(getProps).mockResolvedValue({
      date: scheduledGame.date,
      model_version: "1.2.0",
      generated_at: "2026-01-20T00:00:00Z",
      games: [],
    });
    renderWithQuery(
      <GameDetailDrawer game={scheduledGame} onClose={() => {}} />
    );

    expect(
      await screen.findByText(/Projections for this game are not available yet/)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Market lines are not available for this game yet/)
    ).toBeInTheDocument();
    expect(screen.getByText("Projected player lines")).toBeInTheDocument();
    expect(screen.getByText("Scheduled")).toBeInTheDocument();
    expect(getProps).toHaveBeenCalledWith(
      scheduledGame.date,
      scheduledGame.game_id
    );
  });
});
