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
      className="panel overflow-hidden"
    >
      <div className="bg-league px-4 py-3 text-league-ink">
        <div className="flex items-baseline gap-2">
          <h2 className="font-display text-[22px] font-extrabold uppercase leading-none tracking-[0.01em]">
            Parlay slip
          </h2>
          <span className="rounded border border-white/15 bg-white/10 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.1em]">
            Pro
          </span>
        </div>
        <p className="mt-1.5 text-[10px] leading-4 text-league-muted">
          Correlated pricing is included on Pro and Elite.
        </p>
      </div>

      <div className="p-4">
        <div className="rounded-lg border border-dashed border-line-strong bg-surface-muted/30 px-4 py-6 text-center">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-court-soft text-court">
            <svg
              width="19"
              height="19"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <rect x="4" y="10" width="16" height="10" rx="2" />
              <path d="M8 10V7a4 4 0 0 1 8 0v3" />
            </svg>
          </span>
          <p className="font-display mt-3 text-[18px] font-extrabold tracking-[-0.01em] text-ink">
            Unlock the parlay calculator
          </p>
          <p className="mx-auto mt-1.5 max-w-[250px] text-[10.5px] leading-4 text-muted">
            Simulate same-player markets together, see joint probability and
            fair odds, then compare against your book price.
          </p>
          {legCount > 0 && (
            <p className="mt-3 rounded-md border border-court/20 bg-court-soft px-2.5 py-2 text-[10px] leading-4 text-court">
              {legCount} {legCount === 1 ? "leg" : "legs"} selected and kept in
              this link. Upgrade, then price the slip without rebuilding it.
            </p>
          )}
          <Link href="/account" className="btn btn-primary mt-4 min-h-9">
            View plans
          </Link>
        </div>

        <div className="mt-4 border-t border-line pt-3">
          <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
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
