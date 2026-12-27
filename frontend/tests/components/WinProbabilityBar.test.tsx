import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WinProbabilityBar } from "@/components/ui/WinProbabilityBar";

describe("WinProbabilityBar", () => {
  it("renders split percentages, an accessible label, and fair odds", () => {
    render(<WinProbabilityBar homeProb={0.64} homeTeam="BOS" awayTeam="LAL" />);

    const bar = screen.getByRole("img", {
      name: "LAL 36 percent, BOS 64 percent",
    });
    expect(bar).toBeInTheDocument();
    expect(screen.getByText("Fair LAL")).toBeInTheDocument();
    expect(screen.getByText("2.78")).toBeInTheDocument();
    expect(screen.getByText("1.56")).toBeInTheDocument();
  });

  it("clamps probabilities to the valid range", () => {
    const { rerender } = render(
      <WinProbabilityBar homeProb={1.4} homeTeam="BOS" awayTeam="LAL" />
    );
    expect(
      screen.getByRole("img", { name: "LAL 0 percent, BOS 100 percent" })
    ).toBeInTheDocument();

    rerender(
      <WinProbabilityBar homeProb={-0.2} homeTeam="BOS" awayTeam="LAL" />
    );
    expect(
      screen.getByRole("img", { name: "LAL 100 percent, BOS 0 percent" })
    ).toBeInTheDocument();
  });

  it("omits fair odds when disabled", () => {
    render(
      <WinProbabilityBar
        homeProb={0.5}
        homeTeam="BOS"
        awayTeam="LAL"
        showFairOdds={false}
      />
    );
    expect(screen.queryByText(/Fair /)).not.toBeInTheDocument();
  });
});
