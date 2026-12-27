import { describe, expect, it } from "vitest";
import {
  MAX_PARLAY_LEGS,
  STAT_LABEL,
  STAT_SHORT,
  formatOdds,
  formatPercent,
  formatSignedPercent,
  formatSlateDate,
  isPropStat,
  legKey,
  parseDecimalOdds,
  parseLegsParam,
  sanitizeDecimalOdds,
  serializeLegs,
} from "@/lib/parlay";
import type { PropLeg } from "@/lib/types";

describe("parlay helpers", () => {
  it("recognizes supported prop stats", () => {
    expect(isPropStat("points")).toBe(true);
    expect(isPropStat("pra")).toBe(true);
    expect(isPropStat("steals")).toBe(false);
    expect(STAT_SHORT.points).toBe("PTS");
    expect(STAT_LABEL.pra).toBe("PTS + REB + AST");
  });

  it("builds stable leg keys", () => {
    expect(legKey(12, "assists")).toBe("12:assists");
  });

  it("parses valid legs and skips malformed or duplicate entries", () => {
    const legs = parseLegsParam(
      [
        "1:points:24.5:over",
        "1:points:25.5:under", // duplicate player/stat
        "0:points:20.5:over", // invalid player id
        "2:points:1.5:middle", // invalid direction
        "3:steals:4.5:over", // unsupported stat
        "4:rebounds:6:under", // whole line is not a half line
        "5:assists:6.5", // default direction is over
      ].join(",")
    );

    expect(legs).toEqual([
      { player_id: 1, stat: "points", line: 24.5, direction: "over" },
      { player_id: 5, stat: "assists", line: 6.5, direction: "over" },
    ]);
  });

  it("returns no legs for an empty parameter and enforces the API cap", () => {
    expect(parseLegsParam("   ")).toEqual([]);
    const many = Array.from(
      { length: MAX_PARLAY_LEGS + 3 },
      (_, index) => `${index + 1}:points:${index + 10}.5:over`
    ).join(",");
    expect(parseLegsParam(many)).toHaveLength(MAX_PARLAY_LEGS);
  });

  it("round-trips legs through the URL parameter", () => {
    const legs: PropLeg[] = [
      { player_id: 7, stat: "points", line: 27.5, direction: "over" },
      { player_id: 9, stat: "rebounds", line: 8.5, direction: "under" },
    ];
    expect(parseLegsParam(serializeLegs(legs))).toEqual(legs);
  });

  it("validates and sanitizes decimal odds input", () => {
    expect(parseDecimalOdds(" 2.10 ")).toBe(2.1);
    expect(parseDecimalOdds("1")).toBeNull();
    expect(parseDecimalOdds("")).toBeNull();
    expect(parseDecimalOdds("abc")).toBeNull();
    expect(parseDecimalOdds("Infinity")).toBeNull();

    expect(sanitizeDecimalOdds("abc2.345")).toBe("2.34");
    expect(sanitizeDecimalOdds("12")).toBe("12");
    expect(sanitizeDecimalOdds("12345678.99")).toBe("123456.99");
    expect(sanitizeDecimalOdds("2.3.4")).toBe("2.34");
  });

  it("formats percentages, odds, and slate dates", () => {
    expect(formatPercent(0.1234)).toBe("12.3%");
    expect(formatPercent(0.5, 0)).toBe("50%");
    expect(formatSignedPercent(0.05)).toBe("+5.0%");
    expect(formatSignedPercent(-0.025)).toBe("-2.5%");
    expect(formatSignedPercent(0)).toBe("0.0%");
    expect(formatOdds(1.5)).toBe("1.50");
    expect(formatSlateDate("2026-02-01")).toEqual({
      weekday: "Sun",
      monthDay: "Feb 1",
    });
    expect(formatSlateDate("not-a-date")).toEqual({
      weekday: "not-a-date",
      monthDay: "",
    });
  });
});
