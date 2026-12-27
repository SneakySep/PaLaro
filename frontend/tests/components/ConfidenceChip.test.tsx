import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ConfidenceChip } from "@/components/ui/ConfidenceChip";

describe("ConfidenceChip", () => {
  it("labels strong, solid, and lean edges for either side", () => {
    const { rerender } = render(
      <ConfidenceChip probability={0.7} team="BOS" className="extra" />
    );
    const strong = screen.getByText("Strong lean BOS");
    expect(strong).toBeInTheDocument();
    expect(strong).toHaveClass("extra");

    rerender(<ConfidenceChip probability={0.6} team="LAL" />);
    expect(screen.getByText("Solid lean LAL")).toBeInTheDocument();

    rerender(<ConfidenceChip probability={0.52} team="NYK" />);
    expect(screen.getByText("Lean NYK")).toBeInTheDocument();

    rerender(<ConfidenceChip probability={0.3} team="MIA" />);
    expect(screen.getByText("Strong lean MIA")).toBeInTheDocument();
  });
});
