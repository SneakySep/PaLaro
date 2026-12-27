import { describe, expect, it } from "vitest";
import { readableOn, teamColor, teamLogo } from "@/lib/teamColors";

describe("team colours", () => {
  it("resolves team colours case-insensitively with a neutral fallback", () => {
    expect(teamColor("bos")).toMatchObject({
      primary: "#007A33",
      name: "Celtics",
    });
    expect(teamColor("XYZ")).toEqual({
      primary: "#71717a",
      secondary: "#a1a1aa",
      name: "Team",
    });
  });

  it("builds local logo paths only for known teams", () => {
    expect(teamLogo("lal")).toBe("/team-logos/LAL.svg");
    expect(teamLogo("XYZ")).toBeNull();
    expect(teamLogo("")).toBeNull();
  });

  it("picks dark text on light colours and white text on dark colours", () => {
    expect(readableOn("#ffffff")).toBe("#0a0a0a");
    expect(readableOn("#ccc")).toBe("#0a0a0a");
    expect(readableOn("#000000")).toBe("#ffffff");
    expect(readableOn("#002B5C")).toBe("#ffffff");
  });
});
