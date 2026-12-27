import type { Metadata } from "next";
import Link from "next/link";

import { PlanCards } from "@/components/marketing/PlanCards";
import { SupportLink } from "@/components/marketing/SupportLink";

export const metadata: Metadata = {
  title: "Plans and pricing — PaLaro",
  description:
    "Starter ₱299, Pro ₱799, Elite ₱1,999 per 30 days. NBA predictions, player props, parlay pricing, and CSV exports. Pay with card, GCash, Maya, or QR Ph.",
};

const COMPARISON: Array<{
  feature: string;
  starter: string;
  pro: string;
  elite: string;
}> = [
  {
    feature: "Game predictions",
    starter: "Every game",
    pro: "Every game",
    elite: "Every game",
  },
  {
    feature: "Player props",
    starter: "1 game / day",
    pro: "Full slate",
    elite: "Full slate",
  },
  {
    feature: "Alternate prop lines",
    starter: "—",
    pro: "Included",
    elite: "Included",
  },
  {
    feature: "Parlay lab",
    starter: "—",
    pro: "Up to 6 legs",
    elite: "Up to 10 legs",
  },
  {
    feature: "Game archive",
    starter: "Recent seasons",
    pro: "Full history",
    elite: "Full history",
  },
  {
    feature: "CSV export",
    starter: "—",
    pro: "Slate",
    elite: "Slate + history",
  },
  {
    feature: "Active sessions",
    starter: "1",
    pro: "2",
    elite: "3",
  },
  {
    feature: "Support",
    starter: "Email",
    pro: "Email",
    elite: "Priority",
  },
];

const BILLING_FAQ = [
  {
    question: "What is an access period?",
    answer:
      "A plan buys 30 days of access from the moment payment is confirmed. Renewing before it ends extends your current access rather than resetting it.",
  },
  {
    question: "Will my card be charged automatically?",
    answer:
      "If you check out by card, the subscription renews every 30 days until you cancel. You can cancel from your account and keep access until the end of the paid period. GCash, Maya, and QR Ph payments are one-time passes.",
  },
  {
    question: "Are prices inclusive of tax?",
    answer:
      "Prices are shown in Philippine pesos. Where tax applies, the amount is displayed at checkout before you pay. Official receipts are issued for completed payments where required.",
  },
  {
    question: "Can I switch plans?",
    answer:
      "Yes. Online checkout can renew your current plan or move you to a higher tier. To move down a tier, contact support so we can align the change with your billing period.",
  },
  {
    question: "Do you offer team or analyst seats?",
    answer:
      "PaLaro is built for individual bettors. If you need multiple seats or a commercial arrangement, contact support and we will talk it through.",
  },
];

export default function PricingPage() {
  return (
    <>
      <section className="relative overflow-hidden border-b border-line">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-[420px] overflow-hidden">
          <div className="court-lines" />
        </div>
        <div className="relative mx-auto w-full max-w-[1200px] px-4 pb-12 pt-12 sm:px-6 lg:px-8 lg:pb-16 lg:pt-16">
          <p className="eyebrow">Plans and pricing</p>
          <h1 className="font-display mt-3 max-w-3xl text-[46px] font-black leading-[0.9] tracking-[-0.03em] text-ink sm:text-[64px]">
            Thirty days of access.
            <br />
            One clear price.
          </h1>
          <p className="mt-4 max-w-xl text-[13.5px] leading-6 text-muted">
            Every tier includes the full game board. Higher tiers add the full
            prop slate, alternate lines, deeper parlays, and exports. Prices are
            in Philippine pesos for a 30-day period.
          </p>

          <div className="mt-6 flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
              Payment methods
            </span>
            {["Card", "GCash", "Maya", "QR Ph"].map((method) => (
              <span
                key={method}
                className="rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-semibold text-ink"
              >
                {method}
              </span>
            ))}
            <span className="text-[11px] text-muted">
              Shown methods depend on the live provider configuration.
            </span>
          </div>
        </div>
      </section>

      <section className="mx-auto w-full max-w-[1200px] px-4 py-10 sm:px-6 lg:px-8 lg:py-14">
        <PlanCards />

        <p className="mt-4 text-[11px] leading-4 text-muted">
          Prices include the 30-day access period. Card subscriptions renew
          automatically until cancelled; e-wallet and QR Ph payments are
          one-time passes. Access is personal and limited to the number of
          active sessions shown above.
        </p>
      </section>

      <section className="border-y border-line bg-surface">
        <div className="mx-auto w-full max-w-[1200px] px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
          <div className="max-w-xl">
            <p className="eyebrow">Compare</p>
            <h2 className="font-display mt-3 text-[34px] font-black leading-[0.96] tracking-[-0.025em] text-ink sm:text-[42px]">
              What changes between tiers.
            </h2>
          </div>

          <div className="mt-7 overflow-x-auto rounded-xl border border-line">
            <table className="w-full min-w-[620px] border-collapse text-left">
              <thead>
                <tr className="bg-canvas">
                  <th className="px-4 py-3 text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
                    Feature
                  </th>
                  {["Starter", "Pro", "Elite"].map((name) => (
                    <th
                      key={name}
                      className={`px-4 py-3 text-[11px] font-bold ${
                        name === "Pro" ? "text-court" : "text-ink"
                      }`}
                    >
                      {name}
                      {name === "Pro" && (
                        <span className="ml-1.5 rounded-full bg-court px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-[0.06em] text-white dark:text-[#06101f]">
                          Popular
                        </span>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line bg-surface">
                {COMPARISON.map((row) => (
                  <tr key={row.feature}>
                    <th
                      scope="row"
                      className="px-4 py-3 text-[11.5px] font-medium text-ink"
                    >
                      {row.feature}
                    </th>
                    {[row.starter, row.pro, row.elite].map((value, index) => (
                      <td
                        key={`${row.feature}-${index}`}
                        className={`px-4 py-3 text-[11.5px] ${
                          value === "—" ? "text-muted" : "text-ink"
                        }`}
                      >
                        {value}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="mx-auto grid w-full max-w-[1200px] gap-8 px-4 py-12 sm:px-6 lg:grid-cols-[minmax(0,0.75fr)_minmax(0,1.25fr)] lg:px-8 lg:py-16">
        <div>
          <p className="eyebrow">Billing questions</p>
          <h2 className="font-display mt-3 text-[34px] font-black leading-[0.96] tracking-[-0.025em] text-ink sm:text-[42px]">
            No surprises at checkout.
          </h2>
          <p className="mt-3 text-[12px] leading-5 text-muted">
            Still stuck? Email <SupportLink /> and we will answer within one
            business day.
          </p>
          <Link href="/legal/refunds" className="text-link mt-3 inline-block text-[11.5px]">
            Read the Refund Policy
          </Link>
        </div>

        <div className="divide-y divide-line border-y border-line">
          {BILLING_FAQ.map((item) => (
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
      </section>

      <section className="border-t border-line bg-surface">
        <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-4 px-4 py-10 sm:px-6 lg:px-8">
          <div>
            <h2 className="font-display text-[26px] font-black tracking-[-0.02em] text-ink">
              Ready to see the board?
            </h2>
            <p className="mt-1 text-[11.5px] text-muted">
              Create an account, confirm your email, then choose a plan.
            </p>
          </div>
          <Link href="/signup" className="btn btn-primary min-h-11">
            Create an account
          </Link>
        </div>
      </section>
    </>
  );
}
