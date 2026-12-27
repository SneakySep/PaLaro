"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { getPublicPlans } from "@/lib/api";
import type { Plan } from "@/lib/types";

export function formatPeso(cents: number, currency = "PHP"): string {
  try {
    return new Intl.NumberFormat("en-PH", {
      style: "currency",
      currency,
      maximumFractionDigits: 0,
    }).format(cents / 100);
  } catch {
    return `₱${(cents / 100).toLocaleString()}`;
  }
}

const PLAN_COPY: Record<
  string,
  { tagline: string; highlights: string[]; featured?: boolean }
> = {
  starter: {
    tagline: "For the casual slate.",
    highlights: [
      "Every game prediction",
      "One player-prop game each day",
      "Recent-season archive",
      "One active session",
    ],
  },
  pro: {
    tagline: "For the nightly bettor.",
    featured: true,
    highlights: [
      "Full player-prop slate",
      "Alternate prop lines",
      "Parlay lab up to 6 legs",
      "Full archive + slate CSV export",
      "Two active sessions",
    ],
  },
  elite: {
    tagline: "For the serious operator.",
    highlights: [
      "Everything in Pro",
      "Parlay lab up to 10 legs",
      "Full history CSV export",
      "Priority support and early access",
      "Three active sessions",
    ],
  },
};

const FALLBACK_PLANS: Plan[] = [
  {
    key: "starter",
    name: "Starter",
    rank: 1,
    price_cents: 29900,
    currency: "PHP",
    features: {
      game_predictions: true,
      props: true,
      prop_games: 1,
      alternate_lines: false,
      parlay: false,
      parlay_max_legs: 0,
      parlay_max_draws: 0,
      archive: "recent",
      export: false,
      api_access: false,
      alerts: false,
      max_sessions: 1,
    },
    max_sessions: 1,
  },
  {
    key: "pro",
    name: "Pro",
    rank: 2,
    price_cents: 79900,
    currency: "PHP",
    features: {
      game_predictions: true,
      props: true,
      prop_games: null,
      alternate_lines: true,
      parlay: true,
      parlay_max_legs: 6,
      parlay_max_draws: 40000,
      archive: "full",
      export: "slate",
      api_access: false,
      alerts: false,
      max_sessions: 2,
    },
    max_sessions: 2,
  },
  {
    key: "elite",
    name: "Elite",
    rank: 3,
    price_cents: 199900,
    currency: "PHP",
    features: {
      game_predictions: true,
      props: true,
      prop_games: null,
      alternate_lines: true,
      parlay: true,
      parlay_max_legs: 10,
      parlay_max_draws: 100000,
      archive: "full",
      export: "history",
      api_access: false,
      alerts: false,
      max_sessions: 3,
    },
    max_sessions: 3,
  },
];

export function PlanCards({
  compact = false,
  accessDays = 30,
}: {
  compact?: boolean;
  accessDays?: number;
}) {
  const plansQuery = useQuery({
    queryKey: ["public", "plans"],
    queryFn: getPublicPlans,
    staleTime: 5 * 60_000,
  });
  const plans = (plansQuery.data?.plans ?? FALLBACK_PLANS).filter(
    (plan) => plan.price_cents > 0
  );
  const days = plansQuery.data?.access_days ?? accessDays;

  return (
    <div
      className={`grid gap-4 ${
        compact ? "lg:grid-cols-3" : "md:grid-cols-3"
      }`}
    >
      {plans.map((plan) => {
        const copy = PLAN_COPY[plan.key] ?? {
          tagline: "PaLaro access.",
          highlights: [],
        };
        const featured = Boolean(copy.featured);
        return (
          <div
            key={plan.key}
            className={`panel relative flex flex-col overflow-hidden p-5 ${
              featured
                ? "border-court/40 shadow-[0_24px_60px_-40px_var(--court)]"
                : ""
            }`}
          >
            {featured && (
              <>
                <span
                  className="absolute inset-x-0 top-0 h-[3px] bg-court"
                  aria-hidden="true"
                />
                <span className="absolute right-4 top-4 rounded-full bg-court px-2 py-0.5 text-[11px] font-bold uppercase tracking-[0.12em] text-white dark:text-[#06101f]">
                  Most popular
                </span>
              </>
            )}

            <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
              {plan.name}
            </p>
            <p className="mt-2 flex items-baseline gap-1.5">
              <span className="stat-value text-[38px] text-ink">
                {formatPeso(plan.price_cents, plan.currency)}
              </span>
              <span className="text-[12px] text-muted">/ {days} days</span>
            </p>
            <p className="mt-1.5 text-[11.5px] leading-5 text-muted">
              {copy.tagline} One plan, full access, no lock-in.
            </p>

            <ul className="mt-4 flex flex-1 flex-col gap-2 border-t border-line pt-4">
              {copy.highlights.map((item) => (
                <li
                  key={item}
                  className="flex items-start gap-2 text-[11.5px] leading-5 text-ink"
                >
                  <svg
                    width="13"
                    height="13"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.6"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className="mt-1 shrink-0 text-positive"
                    aria-hidden="true"
                  >
                    <path d="M20 6L9 17l-5-5" />
                  </svg>
                  {item}
                </li>
              ))}
            </ul>

            <Link
              href={`/signup?plan=${encodeURIComponent(plan.key)}`}
              className={`btn mt-5 min-h-11 w-full text-[12px] font-bold uppercase tracking-[0.06em] ${
                featured ? "btn-primary" : ""
              }`}
            >
              {featured ? `Start with ${plan.name}` : `Choose ${plan.name}`}
            </Link>
          </div>
        );
      })}
    </div>
  );
}
