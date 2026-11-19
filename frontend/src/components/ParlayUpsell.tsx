"use client";

import Link from "next/link";

/**
 * Replaces the parlay slip for plans without the calculator.
 *
 * The board stays interactive so a visitor can see which legs they would take;
 * pricing stays behind the plan gate on the API.
 */
export function ParlayUpsell({ legCount }: { legCount: number }) {
  return (
    <aside
      aria-label="Parlay calculator upgrade"
      className="panel relative overflow-hidden"
    >
      <div
        className="absolute inset-x-0 top-0 h-[3px] bg-signal"
        aria-hidden="true"
      />
      <div className="p-4 pt-[1.15rem]">
        <div className="flex items-baseline gap-2">
          <h2 className="font-display text-[21px] font-semibold leading-none tracking-[-0.01em] text-ink">
            Parlay slip
          </h2>
          <span className="rounded-full border border-line bg-surface-muted/60 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted">
            Pro
          </span>
        </div>

        <div className="mt-3 rounded-[12px] border border-dashed border-line-strong bg-surface-muted/30 px-4 py-6 text-center">
          <p className="font-display text-[17px] font-semibold tracking-[-0.01em] text-ink">
            Correlated parlay pricing
          </p>
          <p className="mx-auto mt-1.5 max-w-[240px] text-[10.5px] leading-4 text-muted">
            Simulate same-player markets together, see joint probability and
            fair odds, then compare against your book price. Available on Pro
            and Elite.
          </p>
          {legCount > 0 && (
            <p className="mt-3 rounded-[8px] border border-line bg-surface px-2.5 py-2 text-[10px] leading-4 text-ink">
              {legCount} {legCount === 1 ? "leg" : "legs"} selected and kept in
              this link. Upgrade, then price the slip without rebuilding it.
            </p>
          )}
          <Link href="/account" className="btn mt-4 min-h-9">
            View plans
          </Link>
        </div>

        <div className="mt-4 border-t border-line pt-3">
          <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">
            Included with Pro
          </p>
          <ul className="mt-2 flex flex-col gap-1.5 text-[10.5px] leading-4 text-muted">
            <li>Up to 6 parlay legs, 40,000 simulated games</li>
            <li>Alternate prop lines across the full slate</li>
            <li>Full season archive and CSV slate export</li>
          </ul>
        </div>
      </div>
    </aside>
  );
}
