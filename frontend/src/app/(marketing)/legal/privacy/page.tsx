import type { Metadata } from "next";

import { LegalEntity } from "@/components/marketing/LegalEntity";
import { SupportLink } from "@/components/marketing/SupportLink";

export const metadata: Metadata = {
  title: "Privacy Policy — PaLaro",
  description:
    "How PaLaro collects, uses, shares, and protects personal data under the Philippine Data Privacy Act.",
};

export default function PrivacyPage() {
  return (
    <>
      <h1>Privacy Policy</h1>
      <p className="legal-meta">Effective 1 November 2026</p>

      <p>
        This Privacy Policy explains how PaLaro (&quot;PaLaro&quot;,
        &quot;we&quot;, &quot;us&quot;) handles personal data when you visit our
        website, create an account, buy a plan, or use the Service. We process
        personal data in accordance with the Philippine Data Privacy Act of 2012
        (Republic Act No. 10173), its implementing rules, and issuances of the
        National Privacy Commission (&quot;NPC&quot;).
      </p>

      <h2>1. Who controls your data</h2>
      <p>
        PaLaro is the personal information controller for the data described
        here. For privacy questions, requests, or complaints, contact our
        privacy contact at <SupportLink /> with the subject line &quot;Privacy
        request&quot;. We may ask you to verify your identity before acting on a
        request.
      </p>
      <LegalEntity />

      <h2>2. Data we collect</h2>
      <h3>Account data</h3>
      <ul>
        <li>Name, email address, password hash, and account status.</li>
        <li>
          Two-factor authentication secrets and recovery-code hashes, if you
          enable two-factor authentication.
        </li>
        <li>Language, timezone, and communication preferences.</li>
        <li>Referral code and signup attribution (UTM source, medium, campaign).</li>
      </ul>

      <h3>Billing data</h3>
      <ul>
        <li>
          Plan, subscription status, billing period, invoices, payment amounts,
          currency, and refund records.
        </li>
        <li>
          Provider identifiers and limited payment-method details (for example,
          card brand and last four digits) received from Stripe or PayMongo. We
          do not store full card numbers or e-wallet credentials.
        </li>
        <li>Tax and official-receipt information where required by law.</li>
      </ul>

      <h3>Usage and technical data</h3>
      <ul>
        <li>
          Pages and features used, queries made, exports generated, and actions
          taken in the dashboard.
        </li>
        <li>
          IP address, user agent, device and browser information, session
          identifiers, and security logs.
        </li>
        <li>
          Cookie data needed to keep you signed in and to protect forms against
          cross-site request forgery.
        </li>
        <li>
          Aggregate product analytics, such as which pages are visited and
          which signup step was reached. We aim to use aggregated or
          privacy-respecting analytics rather than advertising profiles.
        </li>
      </ul>

      <h3>Communications</h3>
      <ul>
        <li>
          Emails you send to support, waitlist entries, and delivery metadata
          for transactional email.
        </li>
      </ul>

      <h2>3. Why we use your data</h2>
      <ul>
        <li>To create and secure your account, sign you in, and enforce sessions.</li>
        <li>To provide predictions, props, parlay pricing, archives, and exports.</li>
        <li>To process payments, manage subscriptions, issue receipts, and handle refunds.</li>
        <li>To send transactional email such as verification, password reset, and receipts.</li>
        <li>To prevent fraud, abuse, scraping, and unauthorized access.</li>
        <li>To diagnose errors, measure performance, and improve the product.</li>
        <li>To comply with tax, accounting, consumer-protection, and other legal obligations.</li>
        <li>
          To send product updates or offers where you have opted in. You can
          unsubscribe at any time; transactional messages still apply.
        </li>
      </ul>

      <h2>4. Legal bases</h2>
      <p>
        Depending on the activity, we rely on one or more of the following bases
        under the Data Privacy Act:
      </p>
      <ul>
        <li>
          <strong>Contract</strong> — to create your account, deliver the
          Service, and process the plan you bought.
        </li>
        <li>
          <strong>Legitimate interests</strong> — to secure the Service, prevent
          abuse, improve features, and communicate service information, where
          those interests are not overridden by your rights.
        </li>
        <li>
          <strong>Consent</strong> — for optional marketing email and any
          non-essential cookies or analytics that require it. You may withdraw
          consent at any time without affecting prior processing.
        </li>
        <li>
          <strong>Legal obligation</strong> — to keep tax, accounting, and
          transaction records, and to respond to lawful requests.
        </li>
      </ul>

      <h2>5. Who we share data with</h2>
      <p>
        We do not sell personal data. We share it with service providers that
        help us run PaLaro, under contracts or terms that require appropriate
        confidentiality and security:
      </p>
      <ul>
        <li>
          <strong>Payment processors</strong> — Stripe for card payments and
          PayMongo for GCash, Maya, and QR Ph, as applicable. They process
          payment data under their own privacy policies.
        </li>
        <li>
          <strong>Email delivery</strong> — an SMTP or transactional email
          provider used to send verification, reset, receipt, and service
          messages.
        </li>
        <li>
          <strong>Hosting and infrastructure</strong> — servers, storage, and
          backup providers that host the Service.
        </li>
        <li>
          <strong>Analytics and monitoring</strong> — privacy-respecting product
          analytics, error monitoring, and uptime checks, configured to limit
          personal data.
        </li>
        <li>
          <strong>Professional advisers and authorities</strong> — where needed
          for legal, tax, audit, fraud prevention, or a lawful request.
        </li>
        <li>
          <strong>Business transfers</strong> — if PaLaro is merged, acquired, or
          reorganised, data may transfer as part of that transaction, subject to
          this Policy and applicable law.
        </li>
      </ul>

      <h2>6. International transfers</h2>
      <p>
        Some providers may process data outside the Philippines. Where that
        happens, we take reasonable steps to ensure the transfer is covered by
        appropriate safeguards, such as contractual protections and the
        provider&apos;s security commitments, consistent with the Data Privacy
        Act.
      </p>

      <h2>7. How long we keep data</h2>
      <ul>
        <li>
          Account and access data: while your account is open, then for a
          reasonable period to handle disputes and backups.
        </li>
        <li>
          Billing and tax records: for the period required by Philippine tax and
          accounting rules, even if you delete your account.
        </li>
        <li>
          Security and audit logs: for a limited period appropriate to
          security monitoring and incident response.
        </li>
        <li>
          Marketing preferences: until you unsubscribe or withdraw consent,
          plus a suppression record so we do not contact you again by mistake.
        </li>
        <li>
          Waitlist entries: until the waitlist is closed or you ask us to remove
          your entry.
        </li>
      </ul>

      <h2>8. How we protect data</h2>
      <p>
        We use passwords hashed with a modern algorithm, HTTP-only session
        cookies, CSRF protection, optional two-factor authentication, access
        controls, encrypted transport, and least-privilege administration. No
        method is perfect; if a breach affects your rights, we will notify you
        and the NPC as required by law.
      </p>

      <h2>9. Your rights</h2>
      <p>Subject to the Data Privacy Act, you have the right to:</p>
      <ul>
        <li>be informed about how your data is processed;</li>
        <li>access the personal data we hold about you;</li>
        <li>correct inaccurate or incomplete data;</li>
        <li>
          object to processing, or request blocking or erasure where the law
          allows;
        </li>
        <li>withdraw consent for consent-based processing;</li>
        <li>data portability, where applicable;</li>
        <li>complain to the National Privacy Commission; and</li>
        <li>claim damages for violations of your rights.</li>
      </ul>
      <p>
        You can download a JSON copy of your account data from the account page.
        To exercise another right, email <SupportLink />. We will respond within
        the period required by the NPC. If you are not satisfied, you may
        complain to the NPC at{" "}
        <a
          href="https://www.privacy.gov.ph"
          target="_blank"
          rel="noreferrer"
        >
          privacy.gov.ph
        </a>
        .
      </p>

      <h2>10. Cookies and local storage</h2>
      <p>
        We use strictly necessary cookies to keep you signed in, protect forms
        with a CSRF token, and remember your theme preference. These are needed
        for the Service to work. If we add non-essential analytics or marketing
        cookies, we will provide a consent mechanism where required and update
        this Policy.
      </p>

      <h2>11. Children</h2>
      <p>
        PaLaro is for adults. We do not knowingly collect personal data from
        anyone under 18. If you believe a minor has created an account, contact
        us and we will close it and delete the data as appropriate.
      </p>

      <h2>12. Changes to this Policy</h2>
      <p>
        We may update this Policy to reflect changes in the Service or the law.
        We will post the new version with a new effective date and provide
        additional notice for material changes where appropriate.
      </p>

      <h2>13. Contact</h2>
      <p>
        Privacy questions and requests: <SupportLink />. Please include the email
        address on your account and enough detail for us to identify the data
        you are asking about.
      </p>
    </>
  );
}
