import type { Metadata } from "next";

import { SupportLink } from "@/components/marketing/SupportLink";

export const metadata: Metadata = {
  title: "Refund Policy — PaLaro",
  description:
    "When PaLaro refunds a subscription or pass, how to request one, and how long it takes.",
};

export default function RefundPage() {
  return (
    <>
      <h1>Refund Policy</h1>
      <p className="legal-meta">Effective 1 November 2026</p>

      <p>
        This Refund Policy explains how refunds work for PaLaro subscriptions
        and 30-day passes. It forms part of our{" "}
        <a href="/legal/terms">Terms of Service</a>. Nothing here removes rights
        you have under the Philippine Consumer Act or other mandatory law.
      </p>

      <h2>1. Digital access starts immediately</h2>
      <p>
        PaLaro is a digital service. When a payment is confirmed, your access
        starts immediately and you can use the predictions, props, parlay
        pricing, archive, and exports for the full 30-day period. Because the
        service is delivered instantly and cannot be returned, payments are
        generally <strong>non-refundable</strong> once access has been granted.
      </p>

      <h2>2. When we will refund</h2>
      <p>We will review and, where appropriate, refund:</p>
      <ul>
        <li>
          <strong>Duplicate charges</strong> — you were charged more than once
          for the same period.
        </li>
        <li>
          <strong>Unauthorized charges</strong> — someone used your payment
          method without permission. Contact your provider immediately and tell
          us as well.
        </li>
        <li>
          <strong>Charges after cancellation</strong> — a card renewal was
          charged after you cancelled and the cancellation was recorded before
          the renewal date.
        </li>
        <li>
          <strong>Material service failure</strong> — a paid feature was
          unavailable for a significant part of your period and we could not
          provide a reasonable workaround or extension.
        </li>
        <li>
          <strong>Required by law</strong> — where Philippine law gives you a
          right to a refund.
        </li>
      </ul>

      <h2>3. When we generally will not refund</h2>
      <ul>
        <li>You changed your mind after access started.</li>
        <li>You did not use the Service, forgot to cancel, or lost interest.</li>
        <li>Predictions did not match your expectations or betting results.</li>
        <li>You were suspended for breaching the Terms or abusing the Service.</li>
        <li>
          A short outage, scheduled maintenance, or third-party data delay that
          we resolved or reasonably worked around.
        </li>
        <li>
          You bought the wrong plan by mistake but have already used features
          that are only available on that plan.
        </li>
      </ul>
      <p>
        We may offer a credit, extension, or partial refund instead of a full
        refund where that is fair and you agree.
      </p>

      <h2>4. Cancelling a subscription</h2>
      <p>
        Cancelling stops future card renewals. It does not automatically refund
        the current period. You keep access until the end of the period you
        already paid for, and you can resume before it ends if you change your
        mind. One-time GCash, Maya, and QR Ph passes do not renew and therefore
        do not need cancellation.
      </p>

      <h2>5. How to request a refund</h2>
      <ol>
        <li>
          Email <SupportLink /> from the address on your account, or include that
          address in the message.
        </li>
        <li>
          Include the payment date, amount, plan, and the provider reference or
          invoice number if you have it.
        </li>
        <li>Explain what happened and what outcome you are asking for.</li>
      </ol>
      <p>
        We may ask for additional information to verify the charge and prevent
        fraud. Please do not send full card numbers, one-time passwords, or
        e-wallet credentials.
      </p>

      <h2>6. How long it takes</h2>
      <ul>
        <li>
          We aim to acknowledge a request within two business days and decide
          within ten business days after we have enough information.
        </li>
        <li>
          Approved refunds are sent back through the original payment method.
          Stripe and PayMongo processing times vary; card refunds commonly take
          5–10 business days after approval, and e-wallet timing depends on the
          provider.
        </li>
        <li>
          Bank or provider fees charged outside PaLaro are not controlled by us.
        </li>
      </ul>

      <h2>7. Chargebacks</h2>
      <p>
        Please contact us before filing a chargeback. A chargeback can suspend
        your account while the provider investigates, and we may need to share
        transaction records with the provider to respond. If a chargeback is
        resolved in your favour, we will close the related access; if it is
        resolved in ours, the charge stands.
      </p>

      <h2>8. Changes to this Policy</h2>
      <p>
        We may update this Policy from time to time. The version in effect when
        you bought a plan applies to that purchase, unless a change is required
        by law. The effective date is shown at the top of this page.
      </p>

      <h2>9. Contact</h2>
      <p>
        Refund questions: <SupportLink />. For account or privacy requests, see
        the <a href="/legal/privacy">Privacy Policy</a>.
      </p>
    </>
  );
}
