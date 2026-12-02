import type { Metadata } from "next";

import { LegalEntity } from "@/components/marketing/LegalEntity";
import { SupportLink } from "@/components/marketing/SupportLink";

export const metadata: Metadata = {
  title: "Terms of Service — PaLaro",
  description:
    "The terms that govern PaLaro accounts, subscriptions, and use of the NBA analytics service.",
};

export default function TermsPage() {
  return (
    <>
      <h1>Terms of Service</h1>
      <p className="legal-meta">Effective 1 November 2026</p>

      <p>
        These Terms of Service (&quot;Terms&quot;) govern your access to and use
        of PaLaro (&quot;PaLaro&quot;, &quot;we&quot;, &quot;us&quot;), including
        the website, dashboards, predictions, player projections, parlay
        pricing, exports, and any related services (collectively, the
        &quot;Service&quot;). By creating an account or using the Service, you
        agree to these Terms. If you do not agree, do not use the Service.
      </p>

      <h2>1. Who we are</h2>
      <p>
        PaLaro is an independent sports analytics service operated in the
        Philippines. Our contact address for legal and support matters is{" "}
        <SupportLink />. Business registration, registered address, and tax
        details are provided on official receipts and at checkout where
        required by Philippine law.
      </p>
      <LegalEntity />

      <h2>2. Eligibility</h2>
      <ul>
        <li>
          You must be at least 18 years old and have the legal capacity to enter
          into a binding contract.
        </li>
        <li>
          You must provide accurate account information and keep it current.
        </li>
        <li>
          You are responsible for complying with the laws that apply to you. The
          Service is not directed at anyone in a jurisdiction where its use
          would be unlawful.
        </li>
        <li>
          One account per person. Accounts are personal and may not be shared,
          resold, or used to provide access to third parties.
        </li>
      </ul>

      <h2>3. What PaLaro is — and is not</h2>
      <p>
        PaLaro provides statistical analysis and probabilistic estimates about
        NBA games and player performance. <strong>PaLaro is not a sportsbook,
        gambling operator, bookmaker, or financial adviser.</strong> We do not
        accept wagers, hold funds for wagering, set odds for third parties, or
        pay out winnings. Nothing in the Service is a guarantee, a promise of a
        result, or personalized betting, legal, tax, or financial advice.
      </p>
      <p>
        You are solely responsible for any decision you make using the Service,
        including whether to place a bet, where to place it, and how much to
        stake. Only stake what you can afford to lose. If gambling is affecting
        your life, stop and seek support from a qualified professional.
      </p>

      <h2>4. Accounts and security</h2>
      <ul>
        <li>
          You must keep your password and any two-factor credentials
          confidential. You are responsible for activity under your account.
        </li>
        <li>
          Tell us promptly at <SupportLink /> if you suspect unauthorized
          access. We may revoke sessions and require a password reset.
        </li>
        <li>
          We may suspend or close an account that violates these Terms, creates
          a security or legal risk, or is used to scrape, resell, or overload
          the Service.
        </li>
        <li>
          You may delete your account from the account page. Some records may be
          retained where required by law or for legitimate billing, tax, fraud
          prevention, or dispute purposes.
        </li>
      </ul>

      <h2>5. Plans, payments, and renewals</h2>
      <ul>
        <li>
          Access is sold in 30-day periods in Philippine pesos. The price shown
          at checkout is the price that applies to that purchase.
        </li>
        <li>
          Card payments are processed by Stripe. GCash, Maya, and QR Ph payments
          are processed by PayMongo when available. We do not store full card
          numbers.
        </li>
        <li>
          Card checkouts may create an automatically renewing subscription. It
          renews every 30 days at the then-current price until you cancel.
          Cancelling stops future renewals and leaves access in place until the
          end of the paid period.
        </li>
        <li>
          E-wallet and QR Ph payments are one-time passes. They do not renew
          automatically; you choose when to buy another period.
        </li>
        <li>
          If a payment fails, access may be suspended until the balance is
          settled. We may retry a failed subscription payment through the
          provider.
        </li>
        <li>
          We may change prices or plan features for future periods. We will show
          the applicable price before you pay, and price changes do not affect a
          period you have already paid for.
        </li>
        <li>
          Taxes, official receipts, and other invoicing requirements are handled
          as required by Philippine law. Where tax applies, it is shown at
          checkout.
        </li>
      </ul>

      <h2>6. Refunds</h2>
      <p>
        Refunds are governed by our{" "}
        <a href="/legal/refunds">Refund Policy</a>. In short, digital access
        starts immediately and is generally non-refundable, but we will correct
        duplicate charges, unauthorized charges, and material service failures.
        Nothing in these Terms removes rights you have under Philippine
        consumer law.
      </p>

      <h2>7. Acceptable use</h2>
      <p>You agree not to:</p>
      <ul>
        <li>
          scrape, crawl, automate, or bulk-download the Service except through
          an export feature we provide;
        </li>
        <li>
          resell, sublicense, redistribute, or publicly republish predictions,
          projections, or exports without our written permission;
        </li>
        <li>
          reverse engineer, probe, bypass access controls, or interfere with the
          Service or its infrastructure;
        </li>
        <li>
          use the Service to break any law, infringe rights, or facilitate
          fraud, money laundering, or illegal gambling;
        </li>
        <li>
          share account credentials or use the Service in a way that exceeds the
          session limit of your plan.
        </li>
      </ul>
      <p>
        We may investigate suspected abuse and suspend access while we do. We
        may also report unlawful activity to the appropriate authorities.
      </p>

      <h2>8. Intellectual property</h2>
      <p>
        The Service, including its software, model outputs, design, text, and
        data compilations, is owned by PaLaro or its licensors and is protected
        by applicable intellectual property laws. We grant you a limited,
        non-exclusive, non-transferable, revocable licence to use the Service
        for your personal, non-commercial use during your access period.
      </p>
      <p>
        NBA team names, logos, and other marks belong to their respective
        owners. PaLaro is not affiliated with, endorsed by, or sponsored by the
        National Basketball Association or any team.
      </p>

      <h2>9. Third-party data and availability</h2>
      <p>
        The Service relies on third-party data, including schedules, results,
        and sportsbook lines. That data may be delayed, incomplete, or wrong. We
        work to keep the board accurate, but we do not warrant that any data,
        projection, or price will be error-free or continuously available.
        Maintenance, model refreshes, provider outages, and events outside our
        control may interrupt access.
      </p>

      <h2>10. Disclaimers</h2>
      <p>
        To the maximum extent permitted by law, the Service is provided
        &quot;as is&quot; and &quot;as available&quot; without warranties of any
        kind, express or implied, including merchantability, fitness for a
        particular purpose, and non-infringement. We do not warrant that the
        Service will meet your expectations, that any prediction will be
        correct, or that use of the Service will be profitable.
      </p>

      <h2>11. Limitation of liability</h2>
      <p>
        To the maximum extent permitted by law, PaLaro and its operators,
        employees, and contractors will not be liable for indirect, incidental,
        special, consequential, or punitive damages, or for lost profits,
        lost wagers, lost data, or business interruption, arising from or
        related to the Service. Our aggregate liability for any claim relating
        to the Service will not exceed the amount you paid to PaLaro in the 30
        days before the event giving rise to the claim. Nothing in these Terms
        limits liability that cannot be limited under Philippine law.
      </p>

      <h2>12. Indemnity</h2>
      <p>
        You agree to indemnify and hold harmless PaLaro and its operators from
        claims, losses, and expenses (including reasonable legal fees) arising
        from your use of the Service, your breach of these Terms, or your
        violation of any law or third-party right.
      </p>

      <h2>13. Suspension and termination</h2>
      <p>
        We may suspend or terminate your access if you breach these Terms, if
        required by law, or if your account poses a security, fraud, or
        operational risk. Where practical, we will tell you why. If we terminate
        without cause and you have unused paid access, we will refund the
        unused portion. Sections that by their nature should survive termination
        — including intellectual property, disclaimers, liability, and
        governing law — will survive.
      </p>

      <h2>14. Governing law and disputes</h2>
      <p>
        These Terms are governed by the laws of the Republic of the Philippines.
        Before filing a formal claim, please contact us at <SupportLink /> so we
        can try to resolve the issue. Subject to any mandatory consumer
        protections, the courts of the Philippines will have exclusive
        jurisdiction over disputes arising from these Terms or the Service.
      </p>

      <h2>15. Changes to these Terms</h2>
      <p>
        We may update these Terms from time to time. If a change is material, we
        will post the new version with a new effective date and, where
        appropriate, ask you to accept it before continuing to use the Service.
        Continued use after the effective date means you accept the updated
        Terms.
      </p>

      <h2>16. Contact</h2>
      <p>
        Questions about these Terms? Email <SupportLink />. For privacy
        requests, see the <a href="/legal/privacy">Privacy Policy</a>.
      </p>
    </>
  );
}
