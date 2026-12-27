import { describe, expect, it } from "vitest";
import { addIsoDays, easternTodayIso, easternYear } from "@/lib/slateDate";

describe("Eastern slate dates", () => {
  it("uses US Eastern time for today, including standard and daylight offsets", () => {
    // 03:30 UTC on Jan 1 is still 22:30 on Dec 31 in New York (EST).
    expect(easternTodayIso(new Date("2026-01-01T03:30:00Z"))).toBe(
      "2025-12-31"
    );
    // 02:00 UTC on Jul 1 is 22:00 on Jun 30 in New York (EDT).
    expect(easternTodayIso(new Date("2026-07-01T02:00:00Z"))).toBe(
      "2026-06-30"
    );
    expect(easternTodayIso(new Date("2026-07-01T04:00:00Z"))).toBe(
      "2026-07-01"
    );
    expect(easternYear(new Date("2026-01-01T03:30:00Z"))).toBe(2025);
  });

  it("adds whole days without timezone drift across month and year edges", () => {
    expect(addIsoDays("2026-02-28", 1)).toBe("2026-03-01");
    expect(addIsoDays("2024-02-28", 1)).toBe("2024-02-29");
    expect(addIsoDays("2025-12-31", 1)).toBe("2026-01-01");
    expect(addIsoDays("2026-01-01", -1)).toBe("2025-12-31");
    expect(addIsoDays("2026-03-01", -1)).toBe("2026-02-28");
  });
});
