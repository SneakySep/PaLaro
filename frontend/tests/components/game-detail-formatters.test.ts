import { describe, expect, it } from "vitest";
import {
  formatCount,
  formatEv,
  formatMarketLine,
  formatMinutes,
  formatProjection,
  formatShooting,
  formatStatus,
} from "@/components/game-detail/formatters";

const placeholder = formatMinutes(null);

describe("game detail formatters", () => {
  it("formats game statuses", () => {
    expect(formatStatus("final")).toBe("Final");
    expect(formatStatus("scheduled")).toBe("Scheduled");
    expect(formatStatus("live")).toBe("Live");
  });

  it("formats minutes, counts, projections, and shooting lines", () => {
    expect(placeholder).toBe(formatCount(null));
    expect(formatMinutes(30)).toBe("30");
    expect(formatMinutes(30.25)).toBe("30.3");
    expect(formatMinutes(Number.NaN)).toBe(placeholder);

    expect(formatCount(4.6)).toBe("5");
    expect(formatCount(Number.POSITIVE_INFINITY)).toBe(placeholder);

    expect(formatProjection(12.34)).toBe("12.3");
    expect(formatProjection(undefined)).toBe(placeholder);

    expect(formatShooting(5, 10)).toBe("5-10");
    expect(formatShooting(5, null)).toBe("5-0");
    expect(formatShooting(null, null)).toBe(placeholder);
  });

  it("formats signed market lines and expected value", () => {
    expect(formatMarketLine(2.5)).toBe("+2.5");
    expect(formatMarketLine(-3.5)).toBe("-3.5");
    expect(formatMarketLine(2.5, false)).toBe("2.5");
    expect(formatMarketLine(0.01)).toBe("0.0");
    expect(formatMarketLine(null)).toBe(placeholder);

    expect(formatEv(0.125)).toBe("+12.5%");
    expect(formatEv(-0.02)).toBe("-2.0%");
    expect(formatEv(undefined)).toBe(placeholder);
  });
});
