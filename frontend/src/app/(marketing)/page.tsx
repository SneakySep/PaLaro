import type { Metadata } from "next";
import Link from "next/link";

import { ModelScorecard } from "@/components/marketing/ModelScorecard";
import { PlanCards } from "@/components/marketing/PlanCards";
import { PreviewBoard } from "@/components/marketing/PreviewBoard";

export const metadata: Metadata = {
  title: "PaLaro — NBA predictions for the Philippines",
  description:
    "Game predictions, player props, and a correlated parlay lab for independent NBA bettors. 30-day access from ₱299. Pay with card, GCash, Maya, or QR Ph.",
};

const FEATURES = [
  {
    label: "Game board",
    title: "A win probability you can argue with.",
    body: "Every game on the next seven days, scored by an XGBoost model trained on team form, rest, pace, and matchup history. Fair odds included.",
    detail: "Home win probability · fair decimal odds · model version",
  },
  {
    label: "Player props",
    title: "Projections, not vibes.",
    body: "Points, rebounds, assists, threes, and PRA for every rotation player. Compare the model line with the book line, then take the side the price favors.",
    detail: "Over/under prices · alternate lines · availability adjustment",
  },
  {
    label: "Parlay lab",
    title: "Correlation changes everything.",
    body: "Multiplying leg probabilities overstates a parlay. PaLaro simulates the joint outcome, so same-game legs are priced with the dependence they actually have.",
    detail: "Joint probability · fair odds · EV against a book price",
  },
  {
    label: "Archive + export",
    title: "Check the receipts.",
    body: "Browse completed games and model history, then export the slate or your full game history as CSV for your own spreadsheet or backtest.",
    detail: "Recent or full archive · CSV exports on paid plans",
  },
];

const STEPS = [
  {
    number: "01",
    title: "Create your account",
    body: "Name, email, password. Confirm your email address and you are in. 18+ only.",
  },
  {
    number: "02",
    title: "Pick a 30-day plan",
    body: "Starter, Pro, or Elite. Pay by card, GCash, Maya, or QR Ph. Access starts when the payment clears.",
  },
  {
    number: "03",
    title: "Work the slate",
    body: "Open the board, dig into props, price a parlay, and export the numbers. Renew when you want another 30 days.",
  },
];

const FAQ = [
  {
    question: "Does PaLaro place bets or hold my money?",
    answer:
      "No. PaLaro is an analytics subscription. We do not accept wagers, hold wagering funds, or operate a sportsbook. You decide whether and where to use the numbers.",
  },
  {
    question: "How do I pay?",
    answer:
      "Card payments are processed by Stripe. GCash, Maya, and QR Ph are processed by PayMongo when those methods are enabled for your checkout. All prices are in Philippine pesos.",
  },
  {
    question: "Is this a subscription?",
    answer:
      "Card checkouts can renew automatically every 30 days, and you can cancel from your account at any time. E-wallet and QR Ph payments are one-time 30-day passes; you simply pay again when you want another period.",
  },
  {
    question: "What happens when my access expires?",
    answer:
      "You can still sign in, but predictions and props are locked until you renew. Your account, invoices, and settings stay in place.",
  },
  {
    question: "Can I get a refund?",
    answer:
      "Access is digital and starts immediately, so payments are generally non-refundable. If something is broken or you were charged twice, contact support and we will make it right. See the Refund Policy for the full terms.",
  },
  {
    question: "Is PaLaro affiliated with the NBA?",
    answer:
      "No. PaLaro is an independent analytics service. Team names and logos belong to their respective owners and are used for identification only.",
  },
];

export default function LandingPage() {
  return (
    <>
      {/* Hero */}
      <section className="relative overflow-hidden border-b border-line">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-[620px] overflow-hidden">
          <div className="court-lines" />
        </div>

        <div className="relative mx-auto grid w-full max-w-[1200px] gap-10 px-4 pb-14 pt-12 sm:px-6 lg:grid-cols-[minmax(0,1.02fr)_minmax(0,0.98fr)] lg:items-center lg:gap-14 lg:px-8 lg:pb-20 lg:pt-20">
          <div>
            <p className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-[9.5px] font-bold uppercase tracking-[0.16em] text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-signal" aria-hidden="true" />
              NBA analytics · Philippines
            </p>

            <h1 className="font-display mt-5 max-w-[13ch] text-[52px] font-black leading-[0.88] tracking-[-0.035em] text-ink sm:text-[70px] lg:text-[84px]">
              The slate,
              <br />
              before it tips.
            </h1>

            <p className="mt-5 max-w-lg text-[14px] leading-6 text-muted">
              Game predictions, player props, and a correlated parlay lab in
              one focused workspace. Built for independent bettors who want a
              number, not a tip.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-2.5">
              <Link
                href="/signup"
                className="btn btn-primary min-h-12 px-5 text-[12px] font-bold uppercase tracking-[0.06em]"
              >
                Create an account
              </Link>
              <Link href="/pricing" className="btn min-h-12 px-4 text-[12px]">
                See plans from ₱299
              </Link>
            </div>

            <ul className="mt-7 flex flex-wrap gap-x-5 gap-y-2 text-[10.5px] font-medium text-muted">
              {[
                "30 days of access per payment",
                "Card · GCash · Maya · QR Ph",
                "Cancel card renewals anytime",
              ].map((item) => (
                <li key={item} className="inline-flex items-center gap-1.5">
                  <svg
                    width="12"
                    height="12"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className="text-positive"
                    aria-hidden="true"
                  >
                    <path d="M20 6L9 17l-5-5" />
                  </svg>
                  {item}
                </li>
              ))}
            </ul>

            <p className="mt-6 max-w-md border-l-2 border-line-strong pl-3 text-[10px] leading-4 text-muted">
              PaLaro does not take bets. Predictions are probabilistic
              estimates, not guarantees. 18+ only; play responsibly.
            </p>
          </div>

          <div className="relative">
            <div
              className="pointer-events-none absolute -inset-6 -z-10 rounded-[28px] bg-court-soft/60 blur-2xl"
              aria-hidden="true"
            />
            <PreviewBoard />

            <div className="mt-3 grid grid-cols-3 gap-px overflow-hidden rounded-xl border border-line bg-line">
              {[
                ["Markets", "ML + Props"],
                ["Model", "XGBoost"],
                ["Access", "30 days"],
              ].map(([label, value]) => (
                <div key={label} className="bg-surface px-3 py-2.5">
                  <p className="text-[8.5px] font-bold uppercase tracking-[0.14em] text-muted">
                    {label}
                  </p>
                  <p className="font-display mt-1 text-[12px] font-bold text-ink">
                    {value}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Product */}
      <section
        id="product"
        className="mx-auto w-full max-w-[1200px] scroll-mt-24 px-4 py-14 sm:px-6 lg:px-8 lg:py-20"
      >
        <div className="max-w-2xl">
          <p className="eyebrow">What you get</p>
          <h2 className="font-display mt-3 text-[36px] font-black leading-[0.95] tracking-[-0.025em] text-ink sm:text-[46px]">
            One board. Every angle.
          </h2>
          <p className="mt-3 text-[13px] leading-6 text-muted">
            The same model prices the game, the players inside it, and the
            parlay that combines them. No tab-hopping, no stale numbers.
          </p>
        </div>

        <div className="mt-8 grid gap-4 md:grid-cols-2">
          {FEATURES.map((feature, index) => (
            <article
              key={feature.title}
              className="panel panel-hover flex flex-col p-5"
            >
              <div className="flex items-center justify-between gap-3">
                <span className="rounded-full border border-line bg-surface-muted/60 px-2 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.14em] text-muted">
                  {feature.label}
                </span>
                <span className="stat-value text-[13px] text-line-strong">
                  0{index + 1}
                </span>
              </div>
              <h3 className="font-display mt-3 text-[23px] font-extrabold leading-[1.02] tracking-[-0.02em] text-ink">
                {feature.title}
              </h3>
              <p className="mt-2 flex-1 text-[12px] leading-5 text-muted">
                {feature.body}
              </p>
              <p className="mt-4 border-t border-line pt-3 text-[9.5px] font-semibold uppercase tracking-[0.08em] text-muted">
                {feature.detail}
              </p>
            </article>
          ))}
        </div>
      </section>

      {/* Model */}
      <section className="border-y border-line bg-surface">
        <div className="mx-auto grid w-full max-w-[1200px] gap-8 px-4 py-14 sm:px-6 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:items-center lg:px-8 lg:py-16">
          <div>
            <p className="eyebrow">Open scorecard</p>
            <h2 className="font-display mt-3 text-[34px] font-black leading-[0.96] tracking-[-0.025em] text-ink sm:text-[42px]">
              The model, in the open.
            </h2>
            <p className="mt-3 text-[13px] leading-6 text-muted">
              Metrics come from a chronological hold-out split at training
              time. They describe how the model has performed on games it did
              not train on — not how any single game will go.
            </p>
            <p className="mt-4 text-[10.5px] leading-5 text-muted">
              Accuracy is the share of games where the higher-probability side
              won. ROC AUC measures ranking quality. Log loss penalizes
              confident mistakes.
            </p>
          </div>
          <ModelScorecard />
        </div>
      </section>

      {/* How it works */}
      <section
        id="how-it-works"
        className="mx-auto w-full max-w-[1200px] scroll-mt-24 px-4 py-14 sm:px-6 lg:px-8 lg:py-20"
      >
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-xl">
            <p className="eyebrow">How it works</p>
            <h2 className="font-display mt-3 text-[36px] font-black leading-[0.95] tracking-[-0.025em] text-ink sm:text-[46px]">
              From signup to slate in minutes.
            </h2>
          </div>
          <Link href="/signup" className="btn btn-primary min-h-11">
            Start now
          </Link>
        </div>

        <div className="mt-8 grid gap-4 md:grid-cols-3">
          {STEPS.map((step) => (
            <div key={step.number} className="panel p-5">
              <p className="stat-value text-[34px] text-court">{step.number}</p>
              <h3 className="font-display mt-3 text-[20px] font-extrabold tracking-[-0.01em] text-ink">
                {step.title}
              </h3>
              <p className="mt-2 text-[12px] leading-5 text-muted">
                {step.body}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Pricing */}
      <section className="border-y border-line bg-surface">
        <div className="mx-auto w-full max-w-[1200px] px-4 py-14 sm:px-6 lg:px-8 lg:py-20">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-xl">
              <p className="eyebrow">Pricing</p>
              <h2 className="font-display mt-3 text-[36px] font-black leading-[0.95] tracking-[-0.025em] text-ink sm:text-[46px]">
                Thirty days. One clear price.
              </h2>
              <p className="mt-3 text-[13px] leading-6 text-muted">
                Every plan is a 30-day access period in Philippine pesos. No
                setup fee, no per-pick charges, no lock-in.
              </p>
            </div>
            <Link href="/pricing" className="btn min-h-11">
              Compare plans
            </Link>
          </div>

          <div className="mt-8">
            <PlanCards compact />
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2">
            <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
              Pay with
            </span>
            {["Card", "GCash", "Maya", "QR Ph"].map((method) => (
              <span
                key={method}
                className="rounded-md border border-line bg-canvas px-2.5 py-1 text-[10px] font-semibold text-ink"
              >
                {method}
              </span>
            ))}
            <span className="text-[9.5px] text-muted">
              Availability depends on the configured provider.
            </span>
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section className="mx-auto w-full max-w-[900px] px-4 py-14 sm:px-6 lg:px-8 lg:py-20">
        <p className="eyebrow">Questions</p>
        <h2 className="font-display mt-3 text-[36px] font-black leading-[0.95] tracking-[-0.025em] text-ink sm:text-[44px]">
          Before you sign up.
        </h2>

        <div className="mt-8 divide-y divide-line border-y border-line">
          {FAQ.map((item) => (
            <details key={item.question} className="group py-4">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-[13px] font-semibold text-ink">
                {item.question}
                <span
                  className="text-[16px] leading-none text-muted transition-transform group-open:rotate-45"
                  aria-hidden="true"
                >
                  +
                </span>
              </summary>
              <p className="mt-2 max-w-2xl text-[12px] leading-6 text-muted">
                {item.answer}
              </p>
            </details>
          ))}
        </div>

        <p className="mt-6 text-[11px] leading-5 text-muted">
          Still unsure? Read the{" "}
          <Link href="/legal/terms" className="text-link">
            Terms of Service
          </Link>
          ,{" "}
          <Link href="/legal/privacy" className="text-link">
            Privacy Policy
          </Link>
          , and{" "}
          <Link href="/legal/refunds" className="text-link">
            Refund Policy
          </Link>
          , or contact support from the footer.
        </p>
      </section>

      {/* CTA */}
      <section className="relative overflow-hidden bg-league text-league-ink">
        <div
          className="pointer-events-none absolute inset-0 opacity-20"
          aria-hidden="true"
          style={{
            backgroundImage:
              "linear-gradient(to right, rgba(255,255,255,0.14) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.14) 1px, transparent 1px)",
            backgroundSize: "72px 72px",
            maskImage:
              "radial-gradient(circle at 70% 30%, black, transparent 75%)",
            WebkitMaskImage:
              "radial-gradient(circle at 70% 30%, black, transparent 75%)",
          }}
        />
        <div className="relative mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-6 px-4 py-12 sm:px-6 lg:px-8">
          <div>
            <p className="text-[9.5px] font-bold uppercase tracking-[0.18em] text-league-muted">
              2026 season
            </p>
            <h2 className="font-display mt-2 max-w-xl text-[34px] font-black leading-[0.95] tracking-[-0.025em] text-white sm:text-[44px]">
              Get the board before the next tip-off.
            </h2>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link
              href="/signup"
              className="btn btn-signal min-h-12 px-5 text-[12px] font-bold uppercase tracking-[0.06em]"
            >
              Create an account
            </Link>
            <Link
              href="/pricing"
              className="btn min-h-12 border-white/20 bg-white/5 px-4 text-[12px] text-white hover:bg-white/10"
            >
              View pricing
            </Link>
          </div>
        </div>
      </section>
    </>
  );
}
