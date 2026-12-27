import type { ReactElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AdminHealthPanel } from "@/components/admin/AdminHealthPanel";
import { getAdminHealth } from "@/lib/api";
import type { AdminSystemHealth } from "@/lib/types";

vi.mock("@/lib/api", () => ({
  getAdminHealth: vi.fn(),
}));

const health: AdminSystemHealth = {
  generated_at: "2026-12-27T01:00:00Z",
  overall: "error",
  scoreboard: {
    status: "ok",
    detail: "Slate is synced through the horizon.",
    today_games: 2,
    upcoming_games: 8,
    next_game_date: "2026-12-27",
    last_final_date: "2026-12-26",
    finals_last_7_days: 42,
    unfinished_past: 0,
    horizon_days: 8,
  },
  odds: {
    status: "warning",
    detail: "Odds snapshot is 14 hours old.",
    generated_at: "2026-12-26T11:00:00Z",
    age_hours: 14,
    quotes: 1200,
    stored: 1200,
    events_with_quotes: 30,
    unmatched_games: 1,
    unmatched_players: 2,
    quota_remaining: 400,
    quota_used: 100,
  },
  scheduler: {
    status: "ok",
    detail: "Last snapshot run succeeded.",
    result: "ok",
    last_started_at: "2026-12-27T00:30:00Z",
    last_finished_at: "2026-12-27T00:32:00Z",
    last_error: null,
    scoreboard_updates: 3,
    odds_updates: 20,
  },
  models: {
    status: "ok",
    detail: "Game and player models are fresh.",
    game: {
      version: "1.2.0",
      trained_at: "2026-12-20T00:00:00Z",
      age_days: 7,
      accuracy: 0.68,
      log_loss: 0.61,
      roc_auc: 0.72,
    },
    player: {
      version: "1.0.0",
      trained_at: "2026-12-25T00:00:00Z",
      age_days: 2,
      availability_roc_auc: 0.81,
      points_mae: 4.2,
    },
  },
  accounts: {
    total: 12,
    active: 8,
    pending: 1,
    scheduled: 0,
    expiring_7d: 2,
    expired: 1,
    suspended: 1,
  },
  email: {
    status: "error",
    detail: "3 email(s) queued; oldest waiting 95m.",
    queued: 3,
    failed: 1,
    sent_24h: 5,
    oldest_queued_at: "2026-12-26T23:25:00Z",
    oldest_queued_minutes: 95,
    smtp_configured: true,
    stuck_minutes: 30,
  },
  billing: {
    status: "error",
    detail: "2 failed webhook(s) need replay.",
    active_subscriptions: 5,
    past_due_subscriptions: 1,
    failed_webhooks: 2,
    stale_webhooks: 0,
    failed_refunds: 1,
  },
};

function renderWithQuery(ui: ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
  );
}

describe("AdminHealthPanel", () => {
  beforeEach(() => {
    vi.mocked(getAdminHealth).mockReset();
  });

  it("shows pipeline, email outbox, and billing checks", async () => {
    vi.mocked(getAdminHealth).mockResolvedValue(health);
    renderWithQuery(<AdminHealthPanel />);

    expect(await screen.findByText("Slate")).toBeInTheDocument();
    expect(screen.getByText("Odds pipeline")).toBeInTheDocument();
    expect(screen.getByText("Scheduler")).toBeInTheDocument();
    expect(screen.getByText("Models")).toBeInTheDocument();
    expect(screen.getByText("Email outbox")).toBeInTheDocument();
    expect(screen.getByText("Billing")).toBeInTheDocument();

    expect(screen.getByText("Odds snapshot is 14 hours old.")).toBeInTheDocument();
    expect(
      screen.getByText("3 email(s) queued; oldest waiting 95m.")
    ).toBeInTheDocument();
    expect(screen.getByText("2 failed webhook(s) need replay.")).toBeInTheDocument();
    expect(screen.getByText(/5 sent in 24h/)).toBeInTheDocument();
    expect(screen.getByText(/SMTP configured/)).toBeInTheDocument();
    expect(screen.getByText(/5 active/)).toHaveTextContent(
      "5 active · 1 past due · 1 failed refunds"
    );
    expect(screen.getByText(/12 accounts total/)).toBeInTheDocument();

    // Overall tag is Error, plus individual Warning/Error/Healthy cards.
    expect(screen.getAllByText("Error").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText("Warning")).toBeInTheDocument();
    expect(screen.getAllByText("Healthy").length).toBeGreaterThanOrEqual(1);
  });

  it("refetches when Refresh is clicked", async () => {
    vi.mocked(getAdminHealth).mockResolvedValue(health);
    renderWithQuery(<AdminHealthPanel />);
    await screen.findByText("Slate");

    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));

    await waitFor(() => {
      expect(getAdminHealth).toHaveBeenCalledTimes(2);
    });
  });

  it("recovers from a failed health request via Try again", async () => {
    vi.mocked(getAdminHealth)
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce(health);
    renderWithQuery(<AdminHealthPanel />);

    expect(
      await screen.findByText("Could not read pipeline health.")
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("Slate")).toBeInTheDocument();
    expect(getAdminHealth).toHaveBeenCalledTimes(2);
  });
});
