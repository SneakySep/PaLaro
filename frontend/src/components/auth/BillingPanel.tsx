"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  ApiError,
  cancelBillingSubscription,
  getBillingCatalog,
  getBillingHistory,
  openBillingPortal,
  resumeBillingSubscription,
  startBillingCheckout,
} from "@/lib/api";
import type { Plan } from "@/lib/types";
import { useAuth } from "./AuthProvider";
import { PlanBadge } from "@/components/ui/PlanBadge";

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function formatMoney(cents: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-PH", {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(cents / 100);
  } catch {
    return `${(cents / 100).toFixed(2)} ${currency}`;
  }
}

const METHOD_LABELS: Record<string, string> = {
  card: "Card",
  gcash: "GCash",
  maya: "Maya",
  qrph: "QR Ph",
};

function planHighlights(plan: Plan): string[] {
  const features = plan.features;
  const highlights = [
    features.props
      ? features.prop_games == null
        ? "Full player-prop slate"
        : `${features.prop_games} prop game per day`
      : "Game predictions only",
  ];
  if (features.alternate_lines) highlights.push("Alternate prop lines");
  if (features.parlay) {
    highlights.push(`Parlay up to ${features.parlay_max_legs} legs`);
  }
  if (features.export) {
    highlights.push(
      features.export === "history"
        ? "Slate + full-history CSV"
        : "Slate CSV export"
    );
  }
  highlights.push(
    `${features.max_sessions} active session${
      features.max_sessions === 1 ? "" : "s"
    }`
  );
  return highlights;
}

function StatusBadge({ status }: { status: string }) {
  const positive = status === "active" || status === "trialing";
  const warning = status === "past_due" || status === "incomplete";
  return (
    <span
      className={`rounded-full border px-2 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.1em] ${
        positive
          ? "border-positive/25 bg-positive-soft text-positive"
          : warning
            ? "border-gold/30 bg-gold-soft text-gold"
            : "border-line bg-surface-muted text-muted"
      }`}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function BillingPanel({
  checkoutResult,
}: {
  checkoutResult: "success" | "cancelled" | null;
}) {
  const { user, refresh } = useAuth();
  const queryClient = useQueryClient();
  const [method, setMethod] = useState<string>("card");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmingCancel, setConfirmingCancel] = useState(false);

  const catalogQuery = useQuery({
    queryKey: ["billing", "catalog"],
    queryFn: getBillingCatalog,
    enabled: Boolean(user),
  });
  const historyQuery = useQuery({
    queryKey: ["billing", "history"],
    queryFn: getBillingHistory,
    enabled: Boolean(user),
  });

  const billing = catalogQuery.data;
  const subscription = billing?.subscription ?? null;
  const methods = billing?.methods ?? [];
  const activeMethod = methods.includes(method) ? method : methods[0] ?? "card";
  const isRenewing = activeMethod === "card";
  const accessDays = billing?.access_days ?? 30;
  const hasPlan = Boolean(user?.plan.key);
  const startingPrice = billing?.plans.length
    ? Math.min(...billing.plans.map((plan) => plan.price_cents))
    : null;

  const checkoutMutation = useMutation({
    mutationFn: (planKey: string) =>
      startBillingCheckout(planKey, activeMethod, isRenewing ? "month" : "once"),
    onSuccess: (response) => {
      setError(null);
      window.location.assign(response.checkout_url);
    },
    onError: (cause) => {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not start checkout. Try again."
      );
    },
  });

  const cancelMutation = useMutation({
    mutationFn: cancelBillingSubscription,
    onSuccess: async (response) => {
      setConfirmingCancel(false);
      setNotice(
        response.access_expires_at
          ? `Renewal cancelled. Access continues until ${formatDate(
              response.access_expires_at
            )}.`
          : "Renewal cancelled. Access continues until the end of the period."
      );
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["billing"] }),
        refresh(),
      ]);
    },
    onError: (cause) => {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not cancel the renewal."
      );
    },
  });

  const resumeMutation = useMutation({
    mutationFn: resumeBillingSubscription,
    onSuccess: async () => {
      setNotice("Renewal resumed.");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["billing"] }),
        refresh(),
      ]);
    },
    onError: (cause) => {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not resume the renewal."
      );
    },
  });

  const portalMutation = useMutation({
    mutationFn: openBillingPortal,
    onSuccess: (response) => {
      window.location.assign(response.url);
    },
    onError: (cause) => {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not open the billing portal."
      );
    },
  });

  const sortedHistory = useMemo(
    () => historyQuery.data?.invoices.slice(0, 6) ?? [],
    [historyQuery.data]
  );

  if (!user) return null;

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <div className="flex items-center gap-2">
            <p className="text-[9.5px] font-bold uppercase tracking-[0.16em] text-muted">
              {hasPlan ? "Current plan" : "Subscription"}
            </p>
            <PlanBadge planKey={user.plan.key} name={user.plan.name} />
          </div>
          <h2 className="font-display mt-1.5 text-[28px] font-extrabold leading-none tracking-[-0.01em] text-ink">
            {hasPlan ? user.plan.name : "Choose a plan"}
          </h2>
        </div>
        <div className="text-right">
          <p className="stat-value text-[24px] text-ink">
            {hasPlan
              ? formatMoney(user.plan.price_cents, user.plan.currency)
              : startingPrice != null
                ? formatMoney(startingPrice, "PHP")
                : "—"}
          </p>
          <p className="mt-1 text-[9.5px] text-muted">
            {hasPlan ? `per ${accessDays} days` : `from · ${accessDays} days`}
          </p>
        </div>
      </div>

      {hasPlan ? (
        <div className="grid gap-px bg-line sm:grid-cols-3">
          {[
            ["Access starts", formatDate(user.access_starts_at)],
            ["Access ends", formatDate(user.access_expires_at)],
            [
              "Days left",
              user.days_remaining == null
                ? "No expiry"
                : String(user.days_remaining),
            ],
          ].map(([label, value]) => (
            <div key={label} className="bg-surface px-4 py-3">
              <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
                {label}
              </p>
              <p className="mt-1.5 text-[12px] font-semibold text-ink">{value}</p>
            </div>
          ))}
        </div>
      ) : (
        <p className="border-b border-line px-5 py-3 text-[10.5px] leading-5 text-muted">
          No active access window yet. Choose a plan below to unlock the board.
        </p>
      )}

      {(error || notice || checkoutResult) && (
        <div className="space-y-2 px-5 pt-4">
          {checkoutResult === "success" && (
            <div
              role="status"
              className="rounded-lg border border-positive/25 bg-positive-soft px-3 py-2.5 text-[10.5px] leading-4 text-positive"
            >
              Payment received. Access updates as soon as the provider confirms
              it.{" "}
              <button
                type="button"
                onClick={() => {
                  void refresh();
                  void queryClient.invalidateQueries({ queryKey: ["billing"] });
                }}
                className="font-semibold underline underline-offset-2"
              >
                Refresh access
              </button>
            </div>
          )}
          {checkoutResult === "cancelled" && (
            <div className="rounded-lg border border-line bg-surface-muted/40 px-3 py-2.5 text-[10.5px] leading-4 text-muted">
              Checkout was cancelled. Nothing was charged.
            </div>
          )}
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11px] leading-4 text-signal"
            >
              {error}
            </div>
          )}
          {notice && (
            <div
              role="status"
              className="rounded-lg border border-positive/25 bg-positive-soft px-3 py-2.5 text-[11px] leading-4 text-positive"
            >
              {notice}
            </div>
          )}
        </div>
      )}

      {subscription && (
        <div className="mx-5 mt-4 rounded-xl border border-line bg-surface-muted/30 p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <h3 className="font-display text-[15px] font-extrabold tracking-[-0.01em] text-ink">
                Subscription
              </h3>
              <StatusBadge status={subscription.status} />
            </div>
            <span className="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-muted">
              {subscription.provider}
            </span>
          </div>
          <p className="mt-1.5 text-[10.5px] leading-4 text-muted">
            {subscription.cancel_at_period_end
              ? `Ends ${formatDate(
                  subscription.current_period_end
                )} · future renewals are cancelled.`
              : `Renews ${formatDate(
                  subscription.current_period_end
                )} unless cancelled.`}
          </p>

          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                setError(null);
                portalMutation.mutate();
              }}
              disabled={portalMutation.isPending}
              className="btn min-h-9 text-[10.5px]"
            >
              {portalMutation.isPending ? "Opening…" : "Manage payment method"}
            </button>
            {subscription.cancel_at_period_end ? (
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setNotice(null);
                  resumeMutation.mutate();
                }}
                disabled={resumeMutation.isPending}
                className="btn btn-primary min-h-9 text-[10.5px]"
              >
                {resumeMutation.isPending ? "Resuming…" : "Resume renewal"}
              </button>
            ) : confirmingCancel ? (
              <>
                <button
                  type="button"
                  onClick={() => cancelMutation.mutate()}
                  disabled={cancelMutation.isPending}
                  className="btn min-h-9 border-signal/25 text-[10.5px] text-signal"
                >
                  {cancelMutation.isPending ? "Cancelling…" : "Yes, cancel renewal"}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmingCancel(false)}
                  className="btn btn-ghost min-h-9 text-[10.5px]"
                >
                  Keep it
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmingCancel(true)}
                className="btn min-h-9 text-[10.5px]"
              >
                Cancel renewal
              </button>
            )}
          </div>
        </div>
      )}

      <div className="px-5 py-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-display text-[16px] font-extrabold tracking-[-0.01em] text-ink">
            {hasPlan ? "Renew or upgrade" : "Choose a plan"}
          </h3>
          <span className="text-[9px] font-bold uppercase tracking-[0.12em] text-muted">
            {isRenewing ? `Auto-renew · ${accessDays} days` : `One-time · ${accessDays} days`}
          </span>
        </div>

        {!billing?.enabled ? (
          <p className="mt-2 text-[10.5px] leading-5 text-muted">
            Online billing is not enabled on this deployment. Contact support to
            renew or change your plan.
          </p>
        ) : (
          <>
            {methods.length > 1 && (
              <div className="mt-3">
                <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
                  Payment method
                </p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {methods.map((option) => (
                    <button
                      key={option}
                      type="button"
                      onClick={() => setMethod(option)}
                      aria-pressed={activeMethod === option}
                      className={`rounded-md border px-2.5 py-1.5 text-[10px] font-semibold transition-colors ${
                        activeMethod === option
                          ? "border-court bg-court text-white dark:text-[#06101f]"
                          : "border-line bg-surface text-muted hover:text-ink"
                      }`}
                    >
                      {METHOD_LABELS[option] ?? option}
                    </button>
                  ))}
                </div>
                <p className="mt-1.5 text-[9px] leading-4 text-muted">
                  {isRenewing
                    ? "Card payments renew automatically. You can cancel anytime."
                    : "E-wallet and QR Ph payments buy a one-time 30-day pass."}
                </p>
              </div>
            )}

            <ul className="mt-2 divide-y divide-line">
              {billing.plans.map((plan) => {
                const current = plan.key === user.plan.key;
                const lower = hasPlan && plan.rank < user.plan.rank;
                const pending =
                  checkoutMutation.isPending &&
                  checkoutMutation.variables === plan.key;
                return (
                  <li key={plan.key} className="flex flex-wrap items-start justify-between gap-3 py-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <PlanBadge planKey={plan.key} name={plan.name} />
                        {current && (
                          <span className="rounded-full border border-line bg-surface-muted px-1.5 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.08em] text-muted">
                            Current
                          </span>
                        )}
                        <span className="text-[11px] font-semibold text-ink">
                          {formatMoney(plan.price_cents, plan.currency)}
                        </span>
                      </div>
                      <p className="mt-1 text-[9.5px] leading-4 text-muted">
                        {planHighlights(plan).join(" · ")}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setError(null);
                        setNotice(null);
                        checkoutMutation.mutate(plan.key);
                      }}
                      disabled={checkoutMutation.isPending || lower}
                      className={`btn min-h-9 shrink-0 text-[10.5px] ${
                        current ? "btn-primary" : ""
                      }`}
                      title={lower ? "Downgrades are handled by support so unused time is not lost." : undefined}
                      aria-label={lower ? `${plan.name} is a lower tier; contact support` : `${current ? "Renew" : "Upgrade to"} ${plan.name}`}
                    >
                      {lower
                        ? "Contact support"
                        : pending
                        ? "Opening…"
                        : current
                          ? `Renew +${accessDays}d`
                          : "Upgrade"}
                    </button>
                  </li>
                );
              })}
            </ul>

            <p className="mt-2 text-[9px] leading-4 text-muted">
              Access starts or extends only after the provider confirms payment.
              Upgrades take effect immediately; unused time is not prorated.
            </p>
          </>
        )}
      </div>

      <div className="border-t border-line px-5 py-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-display text-[16px] font-extrabold tracking-[-0.01em] text-ink">
            Billing history
          </h3>
          {historyQuery.isFetching && (
            <span className="text-[9px] text-muted">Refreshing…</span>
          )}
        </div>

        {historyQuery.isLoading ? (
          <div className="mt-2 skeleton h-20 w-full rounded-lg" />
        ) : sortedHistory.length === 0 ? (
          <p className="mt-2 text-[10.5px] leading-5 text-muted">
            No invoices yet. Your receipts appear here after the first payment.
          </p>
        ) : (
          <ul className="mt-2 divide-y divide-line">
            {sortedHistory.map((invoice) => (
              <li
                key={invoice.id}
                className="flex items-center justify-between gap-3 py-2"
              >
                <div className="min-w-0">
                  <p className="truncate text-[10.5px] font-medium text-ink">
                    {invoice.number ?? `Invoice ${invoice.id}`}
                  </p>
                  <p className="text-[9px] text-muted">
                    {formatDate(invoice.paid_at ?? invoice.created_at)} ·{" "}
                    {invoice.status.replace(/_/g, " ")}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <span className="text-[10.5px] font-semibold tabular-nums text-ink">
                    {formatMoney(invoice.total_cents, invoice.currency)}
                  </span>
                  {invoice.hosted_url && (
                    <a
                      href={invoice.hosted_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[9.5px] font-medium text-link"
                    >
                      View
                    </a>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
