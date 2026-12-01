import Link from "next/link";

import { SupportLink } from "./SupportLink";

const PRODUCT_LINKS = [
  { href: "/#product", label: "What you get" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/pricing", label: "Plans and pricing" },
  { href: "/signup", label: "Create an account" },
];

const LEGAL_LINKS = [
  { href: "/legal/terms", label: "Terms of Service" },
  { href: "/legal/privacy", label: "Privacy Policy" },
  { href: "/legal/refunds", label: "Refund Policy" },
];

export function MarketingFooter() {
  return (
    <footer className="border-t border-line bg-surface">
      <div className="mx-auto max-w-[1200px] px-4 py-10 sm:px-6 lg:px-8">
        <div className="grid gap-8 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <p className="font-display text-[22px] font-extrabold tracking-[-0.02em] text-ink">
              PaLaro<span className="text-signal">.</span>
            </p>
            <p className="mt-2 max-w-xs text-[11.5px] leading-5 text-muted">
              NBA game predictions, player props, and correlated parlay pricing
              for independent bettors in the Philippines.
            </p>
            <p className="mt-4 text-[10px] font-semibold uppercase tracking-[0.12em] text-muted">
              18+ only · Play responsibly
            </p>
          </div>

          <div>
            <h2 className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
              Product
            </h2>
            <ul className="mt-3 space-y-2">
              {PRODUCT_LINKS.map((link) => (
                <li key={link.href}>
                  <Link
                    href={link.href}
                    className="text-[11.5px] text-ink transition-colors hover:text-court"
                  >
                    {link.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h2 className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
              Legal
            </h2>
            <ul className="mt-3 space-y-2">
              {LEGAL_LINKS.map((link) => (
                <li key={link.href}>
                  <Link
                    href={link.href}
                    className="text-[11.5px] text-ink transition-colors hover:text-court"
                  >
                    {link.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h2 className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
              Support
            </h2>
            <ul className="mt-3 space-y-2 text-[11.5px] text-ink">
              <li>
                <SupportLink />
              </li>
              <li>
                <Link
                  href="/login"
                  className="transition-colors hover:text-court"
                >
                  Sign in
                </Link>
              </li>
              <li>
                <Link
                  href="/signup"
                  className="transition-colors hover:text-court"
                >
                  Get started
                </Link>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-9 border-t border-line pt-5">
          <p className="text-[10px] leading-5 text-muted">
            PaLaro is an independent sports analytics service. It is not
            affiliated with, endorsed by, or sponsored by the National
            Basketball Association or any team. Team names and logos are the
            property of their respective owners. PaLaro does not accept wagers,
            hold funds for wagering, or operate a sportsbook. Predictions are
            probabilistic estimates, not guarantees. If gambling is affecting
            your life, seek support from a qualified professional.
          </p>
          <p className="mt-3 text-[10px] text-muted">
            © 2026 PaLaro. All rights reserved.
          </p>
        </div>
      </div>
    </footer>
  );
}
