import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TeamBadge } from "@/components/ui/TeamBadge";

describe("TeamBadge", () => {
  it("renders a local logo plate for known teams", () => {
    const { container } = render(<TeamBadge abbr="bos" showName />);
    const image = container.querySelector("img");
    expect(image).not.toBeNull();
    expect(decodeURIComponent(image?.getAttribute("src") ?? "")).toContain(
      "/team-logos/BOS.svg"
    );
    expect(image?.parentElement).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByText("Celtics")).toBeInTheDocument();
  });

  it("falls back to a readable abbreviation tile for unknown teams", () => {
    render(<TeamBadge abbr="XYZ" size="lg" />);
    const tile = screen.getByText("XYZ");
    expect(tile).toHaveAttribute("aria-hidden", "true");
    expect(tile).toHaveStyle({ backgroundColor: "#71717a", color: "#ffffff" });
    expect(document.querySelector("img")).toBeNull();
  });

  it("hides the team name unless showName is set", () => {
    render(<TeamBadge abbr="LAL" />);
    expect(screen.queryByText("Lakers")).not.toBeInTheDocument();
  });
});
