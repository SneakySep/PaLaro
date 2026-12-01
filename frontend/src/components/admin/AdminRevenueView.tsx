"use client";

import { FormEvent, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  ApiError,
  getAdminFunnel,
  getAdminInvoices,
  getAdminRevenue,
  getAdminSubscriptions,
  getAdminWaitlist,
  getAdminWebhooks,
  refundAdminPayment,
  replayAdminWebhook,
} from "@/lib/api";
import { SectionHeader } from "@/components/ui/SectionHeader";

type RevenueTab =
  | "overview"
  | "subscriptions"
  | "invoices"
  | "webhooks"
  | "waitlist"
  | "funnel";

const TABS: Array<{ key: RevenueTab; label: string }> = [
  { key: "overview", label: "Overview" },
  { key: "subscriptions", label: "Subscriptions" },
  { key: "invoices", label: "Invoices" },
  { key: "webhooks", label: "Webhooks" },
  { key: "waitlist", label: "Waitlist" },
  { key: "funnel", label: "Funnel" },
];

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

function formatDateTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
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

function StatusPill({ status }: { status: string }) {
  const positive = ["paid", "active", "trialing", "processed", "succeeded"].includes(
    status
  );
  const warning = ["past_due", "incomplete", "received", "pending", "failed"].includes(
    status
  );
  return (
    <span
      className={`inline-flex rounded-full border px-1.5 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.08em] ${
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

function Metric({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div className="bg-surface px-4 py-3.5">
      <p className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
        {label}
      </p>
      <p className="stat-value mt-1.5 text-[26px] text-ink">{value}</p>
      {hint && <p className="mt-1 text-[9px] text-muted">{hint}</p>}
    </div>
  );
}

function EmptyRow({ children }: { children: React.ReactNode }) {
  return <p className="px-4 py-6 text-[11.5px] text-muted">{children}</p>;
}

export function AdminRevenueView({ onBack }: { onBack: () => void }) {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<RevenueTab>("overview");
  const [subStatus, setSubStatus] = useState("");
  const [webhookStatus, setWebhookStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [refundTarget, setRefundTarget] = useState<{
    id: number;
    maxCents: number;
    currency: string;
    email: string | null;
  } | null>(null);
  const [refundAmount, setRefundAmount] = useState("");
  const [refundReason, setRefundReason] = useState("");

  const revenueQuery = useQuery({
    queryKey: ["admin", "revenue"],
    queryFn: getAdminRevenue,
    enabled: tab === "overview",
  });
  const subscriptionsQuery = useQuery({
    queryKey: ["admin", "subscriptions", subStatus],
    queryFn: () => getAdminSubscriptions(subStatus || undefined),
    enabled: tab === "subscriptions",
  });
  const invoicesQuery = useQuery({
    queryKey: ["admin", "invoices"],
    queryFn: () => getAdminInvoices(100),
    enabled: tab === "invoices",
  });
  const webhooksQuery = useQuery({
    queryKey: ["admin", "webhooks", webhookStatus],
    queryFn: () => getAdminWebhooks(webhookStatus || undefined),
    enabled: tab === "webhooks",
  });
  const waitlistQuery = useQuery({
    queryKey: ["admin", "waitlist"],
    queryFn: getAdminWaitlist,
    enabled: tab === "waitlist",
  });
  const funnelQuery = useQuery({
    queryKey: ["admin", "funnel"],
    queryFn: () => getAdminFunnel(30),
    enabled: tab === "funnel",
  });

  const refreshRevenue = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["admin", "revenue"] }),
      queryClient.invalidateQueries({ queryKey: ["admin", "invoices"] }),
      queryClient.invalidateQueries({ queryKey: ["admin", "subscriptions"] }),
    ]);
  };

  const refundMutation = useMutation({
    mutationFn: ({
      paymentId,
      amountCents,
      reason,
    }: {
      paymentId: number;
      amountCents: number;
      reason: string;
    }) => refundAdminPayment(paymentId, amountCents, reason),
    onSuccess: async (response) => {
      setRefundTarget(null);
      setRefundAmount("");
      setRefundReason("");
      setError(null);
      setNotice(
        `Refund recorded: ${formatMoney(
          response.amount_cents,
          revenueQuery.data?.currency ?? "PHP"
        )}.`
      );
      await refreshRevenue();
    },
    onError: (cause) => {
      setError(
        cause instanceof ApiError ? cause.message : "Could not issue the refund."
      );
    },
  });

  const replayMutation = useMutation({
    mutationFn: replayAdminWebhook,
    onSuccess: async (response) => {
      setError(null);
      setNotice(
        response.applied
          ? "Webhook replayed and applied."
          : `Webhook replay finished: ${response.status.replace(/_/g, " ")}.`
      );
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["admin", "webhooks"] }),
        refreshRevenue(),
      ]);
    },
    onError: (cause) => {
      setError(
        cause instanceof ApiError ? cause.message : "Could not replay the event."
      );
    },
  });

  const submitRefund = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!refundTarget) return;
    const pesos = Number(refundAmount);
    if (!Number.isFinite(pesos) || pesos <= 0) {
      setError("Enter a refund amount greater than zero.");
      return;
    }
    const cents = Math.round(pesos * 100);
    if (cents > refundTarget.maxCents) {
      setError(
        `The maximum refundable amount is ${formatMoney(
          refundTarget.maxCents,
          refundTarget.currency
        )}.`
      );
      return;
    }
    refundMutation.mutate({
      paymentId: refundTarget.id,
      amountCents: cents,
      reason: refundReason.trim(),
    });
  };

  const funnelRows = useMemo(() => {
    const events = funnelQuery.data?.events ?? {};
    const entries = Object.entries(events).sort((a, b) => b[1] - a[1]);
    const max = entries[0]?.[1] ?? 1;
    return entries.map(([name, count]) => ({
      name,
      count,
      width: Math.max(4, Math.round((count / max) * 100)),
    }));
  }, [funnelQuery.data]);

  const revenue = revenueQuery.data;

  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[440px] overflow-hidden">
        <div className="court-lines" />
      </div>

      <main className="relative mx-auto w-full max-w-[1360px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6">
        <SectionHeader
          eyebrow="Admin workspace"
          title="Revenue and operations"
          description="Track collections and renewals, issue refunds, inspect provider webhooks, and review the acquisition funnel."
          action={
            <button type="button" onClick={onBack} className="btn min-h-9">
              Back to accounts
            </button>
          }
        />

        <div className="mt-5 flex flex-wrap gap-1.5 border-b border-line pb-2">
          {TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => {
                setTab(item.key);
                setError(null);
                setNotice(null);
              }}
              aria-pressed={tab === item.key}
              className={`rounded-md px-3 py-1.5 text-[11px] font-semibold transition-colors ${
                tab === item.key
                  ? "bg-ink text-canvas"
                  : "text-muted hover:bg-surface-muted hover:text-ink"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {(error || notice) && (
          <div className="mt-4 space-y-2">
            {error && (
              <div
                role="alert"
                className="rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11px] leading-5 text-signal"
              >
                {error}
              </div>
            )}
            {notice && (
              <div
                role="status"
                className="rounded-lg border border-positive/25 bg-positive-soft px-3 py-2.5 text-[11px] leading-5 text-positive"
              >
                {notice}
              </div>
            )}
          </div>
        )}

        {tab === "overview" && (
          <div className="mt-5">
            {revenueQuery.isLoading ? (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {Array.from({ length: 4 }).map((_, index) => (
                  <div key={index} className="skeleton h-24 rounded-xl" />
                ))}
              </div>
            ) : revenueQuery.isError ? (
              <p className="text-[12px] text-muted">
                Could not load revenue. Try again.
              </p>
            ) : revenue ? (
              <>
                <div className="grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
                  <Metric
                    label="MRR"
                    value={formatMoney(revenue.mrr_cents, revenue.currency)}
                    hint={`${revenue.active_subscriptions} active subscription${
                      revenue.active_subscriptions === 1 ? "" : "s"
                    }`}
                  />
                  <Metric
                    label="Net collected · 30d"
                    value={formatMoney(revenue.net_30d_cents, revenue.currency)}
                    hint={`${revenue.payments_30d} payment${
                      revenue.payments_30d === 1 ? "" : "s"
                    }`}
                  />
                  <Metric
                    label="Gross · 30d"
                    value={formatMoney(revenue.gross_30d_cents, revenue.currency)}
                    hint={`${formatMoney(
                      revenue.refunded_30d_cents,
                      revenue.currency
                    )} refunded`}
                  />
                  <Metric
                    label="Past due"
                    value={String(revenue.past_due_subscriptions)}
                    hint={`${revenue.refunds_30d} refund${
                      revenue.refunds_30d === 1 ? "" : "s"
                    } in 30 days`}
                  />
                </div>

                <section className="panel mt-4 overflow-hidden">
                  <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
                    <h2 className="font-display text-[18px] font-extrabold tracking-[-0.01em] text-ink">
                      Recent payments
                    </h2>
                    <button
                      type="button"
                      onClick={() => void revenueQuery.refetch()}
                      className="btn min-h-8 text-[10px]"
                    >
                      Refresh
                    </button>
                  </div>

                  {revenue.recent_payments.length === 0 ? (
                    <EmptyRow>No payments recorded yet.</EmptyRow>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full min-w-[760px] border-collapse text-left">
                        <thead>
                          <tr className="border-b border-line bg-surface-muted/35 text-[9px] font-bold uppercase tracking-[0.12em] text-muted">
                            <th className="px-4 py-2.5">Customer</th>
                            <th className="px-3 py-2.5">Provider</th>
                            <th className="px-3 py-2.5">Amount</th>
                            <th className="px-3 py-2.5">Status</th>
                            <th className="px-3 py-2.5">Paid</th>
                            <th className="px-3 py-2.5">Action</th>
                          </tr>
                        </thead>
                        <tbody>
                          {revenue.recent_payments.map((payment) => {
                            const refundable =
                              payment.amount_cents - payment.refunded_cents;
                            return (
                              <tr
                                key={payment.id}
                                className="border-b border-line align-top last:border-0"
                              >
                                <td className="px-4 py-2.5 text-[11px] text-ink">
                                  {payment.email ?? "—"}
                                </td>
                                <td className="px-3 py-2.5 text-[10px] text-muted">
                                  {payment.provider}
                                  {payment.method ? ` · ${payment.method}` : ""}
                                </td>
                                <td className="px-3 py-2.5 text-[11px] font-semibold tabular-nums text-ink">
                                  {formatMoney(
                                    payment.amount_cents,
                                    payment.currency
                                  )}
                                  {payment.refunded_cents > 0 && (
                                    <span className="block text-[9px] font-normal text-muted">
                                      {formatMoney(
                                        payment.refunded_cents,
                                        payment.currency
                                      )}{" "}
                                      refunded
                                    </span>
                                  )}
                                </td>
                                <td className="px-3 py-2.5">
                                  <StatusPill status={payment.status} />
                                </td>
                                <td className="px-3 py-2.5 text-[10px] text-muted">
                                  {formatDateTime(payment.paid_at)}
                                </td>
                                <td className="px-3 py-2.5">
                                  {refundable > 0 &&
                                  payment.status === "paid" ? (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setError(null);
                                        setNotice(null);
                                        setRefundTarget({
                                          id: payment.id,
                                          maxCents: refundable,
                                          currency: payment.currency,
                                          email: payment.email,
                                        });
                                        setRefundAmount(
                                          (refundable / 100).toFixed(2)
                                        );
                                        setRefundReason("");
                                      }}
                                      className="btn min-h-8 px-2 text-[9.5px]"
                                    >
                                      Refund
                                    </button>
                                  ) : (
                                    <span className="text-[9.5px] text-muted">
                                      —
                                    </span>
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>

                {refundTarget && (
                  <section className="panel mt-4 p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <h3 className="font-display text-[16px] font-extrabold text-ink">
                          Refund payment #{refundTarget.id}
                        </h3>
                        <p className="mt-1 text-[10.5px] text-muted">
                          {refundTarget.email ?? "Unknown customer"} · up to{" "}
                          {formatMoney(
                            refundTarget.maxCents,
                            refundTarget.currency
                          )}{" "}
                          refundable
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setRefundTarget(null)}
                        className="btn btn-ghost min-h-8 text-[10px]"
                      >
                        Close
                      </button>
                    </div>
                    <form
                      onSubmit={submitRefund}
                      className="mt-3 grid gap-2 sm:grid-cols-[140px_minmax(0,1fr)_auto]"
                    >
                      <label className="flex flex-col gap-1">
                        <span className="text-[9px] font-bold uppercase tracking-[0.12em] text-muted">
                          Amount ({refundTarget.currency})
                        </span>
                        <input
                          type="number"
                          min="0.01"
                          step="0.01"
                          value={refundAmount}
                          onChange={(event) =>
                            setRefundAmount(event.target.value)
                          }
                          required
                          className="control w-full tabular-nums"
                        />
                      </label>
                      <label className="flex flex-col gap-1">
                        <span className="text-[9px] font-bold uppercase tracking-[0.12em] text-muted">
                          Reason
                        </span>
                        <input
                          type="text"
                          value={refundReason}
                          onChange={(event) =>
                            setRefundReason(event.target.value)
                          }
                          maxLength={500}
                          placeholder="Duplicate charge, customer request…"
                          className="control w-full"
                        />
                      </label>
                      <button
                        type="submit"
                        disabled={refundMutation.isPending}
                        className="btn min-h-11 self-end border-signal/25 text-signal"
                      >
                        {refundMutation.isPending
                          ? "Refunding…"
                          : "Issue refund"}
                      </button>
                    </form>
                  </section>
                )}
              </>
            ) : null}
          </div>
        )}

        {tab === "subscriptions" && (
          <section className="panel mt-5 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
              <h2 className="font-display text-[18px] font-extrabold tracking-[-0.01em] text-ink">
                Subscriptions
              </h2>
              <select
                value={subStatus}
                onChange={(event) => setSubStatus(event.target.value)}
                className="control select-control"
                aria-label="Filter subscriptions by status"
              >
                <option value="">All statuses</option>
                {["active", "trialing", "past_due", "canceled", "incomplete"].map(
                  (status) => (
                    <option key={status} value={status}>
                      {status.replace(/_/g, " ")}
                    </option>
                  )
                )}
              </select>
            </div>
            {subscriptionsQuery.isLoading ? (
              <div className="p-4">
                <div className="skeleton h-24 w-full rounded-lg" />
              </div>
            ) : subscriptionsQuery.data?.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-line bg-surface-muted/35 text-[9px] font-bold uppercase tracking-[0.12em] text-muted">
                      <th className="px-4 py-2.5">Customer</th>
                      <th className="px-3 py-2.5">Provider</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5">Renews / ends</th>
                      <th className="px-3 py-2.5">Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {subscriptionsQuery.data.map((subscription) => (
                      <tr
                        key={subscription.id}
                        className="border-b border-line last:border-0"
                      >
                        <td className="px-4 py-2.5 text-[11px] text-ink">
                          {subscription.email ?? "—"}
                        </td>
                        <td className="px-3 py-2.5 text-[10px] text-muted">
                          {subscription.provider}
                        </td>
                        <td className="px-3 py-2.5">
                          <StatusPill status={subscription.status} />
                          {subscription.cancel_at_period_end && (
                            <span className="ml-1 text-[9px] text-muted">
                              cancelling
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-[10px] text-muted">
                          {formatDate(subscription.current_period_end)}
                        </td>
                        <td className="px-3 py-2.5 text-[10px] text-muted">
                          {formatDate(subscription.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyRow>No subscriptions match this filter.</EmptyRow>
            )}
          </section>
        )}

        {tab === "invoices" && (
          <section className="panel mt-5 overflow-hidden">
            <div className="border-b border-line px-4 py-3">
              <h2 className="font-display text-[18px] font-extrabold tracking-[-0.01em] text-ink">
                Invoices
              </h2>
            </div>
            {invoicesQuery.isLoading ? (
              <div className="p-4">
                <div className="skeleton h-24 w-full rounded-lg" />
              </div>
            ) : invoicesQuery.data?.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-line bg-surface-muted/35 text-[9px] font-bold uppercase tracking-[0.12em] text-muted">
                      <th className="px-4 py-2.5">Invoice</th>
                      <th className="px-3 py-2.5">Customer</th>
                      <th className="px-3 py-2.5">Total</th>
                      <th className="px-3 py-2.5">Refunded</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5">Paid</th>
                    </tr>
                  </thead>
                  <tbody>
                    {invoicesQuery.data.map((invoice) => (
                      <tr
                        key={invoice.id}
                        className="border-b border-line last:border-0"
                      >
                        <td className="px-4 py-2.5 text-[10.5px] font-medium text-ink">
                          {invoice.number ?? `#${invoice.id}`}
                        </td>
                        <td className="px-3 py-2.5 text-[10.5px] text-muted">
                          {invoice.email ?? "—"}
                        </td>
                        <td className="px-3 py-2.5 text-[10.5px] font-semibold tabular-nums text-ink">
                          {formatMoney(invoice.total_cents, invoice.currency)}
                        </td>
                        <td className="px-3 py-2.5 text-[10.5px] tabular-nums text-muted">
                          {formatMoney(
                            invoice.amount_refunded_cents,
                            invoice.currency
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          <StatusPill status={invoice.status} />
                        </td>
                        <td className="px-3 py-2.5 text-[10px] text-muted">
                          {formatDate(invoice.paid_at ?? invoice.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyRow>No invoices yet.</EmptyRow>
            )}
          </section>
        )}

        {tab === "webhooks" && (
          <section className="panel mt-5 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
              <div>
                <h2 className="font-display text-[18px] font-extrabold tracking-[-0.01em] text-ink">
                  Provider webhooks
                </h2>
                <p className="mt-0.5 text-[9.5px] text-muted">
                  Every event is stored. Replays are safe to run more than once.
                </p>
              </div>
              <select
                value={webhookStatus}
                onChange={(event) => setWebhookStatus(event.target.value)}
                className="control select-control"
                aria-label="Filter webhooks by status"
              >
                <option value="">All statuses</option>
                {["received", "processed", "failed", "ignored"].map((status) => (
                  <option key={status} value={status}>
                    {status}
                  </option>
                ))}
              </select>
            </div>
            {webhooksQuery.isLoading ? (
              <div className="p-4">
                <div className="skeleton h-24 w-full rounded-lg" />
              </div>
            ) : webhooksQuery.data?.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[820px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-line bg-surface-muted/35 text-[9px] font-bold uppercase tracking-[0.12em] text-muted">
                      <th className="px-4 py-2.5">Event</th>
                      <th className="px-3 py-2.5">Type</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5">Received</th>
                      <th className="px-3 py-2.5">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {webhooksQuery.data.map((event) => (
                      <tr
                        key={event.id}
                        className="border-b border-line align-top last:border-0"
                      >
                        <td className="px-4 py-2.5">
                          <p className="font-mono text-[9.5px] text-ink">
                            {event.event_id}
                          </p>
                          <p className="text-[9px] text-muted">{event.provider}</p>
                          {event.last_error && (
                            <p className="mt-0.5 max-w-[280px] text-[9px] text-signal">
                              {event.last_error}
                            </p>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-[10px] text-muted">
                          {event.event_type}
                        </td>
                        <td className="px-3 py-2.5">
                          <StatusPill status={event.status} />
                          <span className="ml-1 text-[9px] text-muted">
                            {event.attempts} attempt
                            {event.attempts === 1 ? "" : "s"}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-[10px] text-muted">
                          {formatDateTime(event.received_at)}
                        </td>
                        <td className="px-3 py-2.5">
                          <button
                            type="button"
                            onClick={() => {
                              setError(null);
                              setNotice(null);
                              replayMutation.mutate(event.id);
                            }}
                            disabled={
                              replayMutation.isPending ||
                              event.status === "processed"
                            }
                            className="btn min-h-8 px-2 text-[9.5px]"
                          >
                            {event.status === "processed" ? "Processed" : "Replay"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyRow>No webhook events yet.</EmptyRow>
            )}
          </section>
        )}

        {tab === "waitlist" && (
          <section className="panel mt-5 overflow-hidden">
            <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
              <h2 className="font-display text-[18px] font-extrabold tracking-[-0.01em] text-ink">
                Waitlist
              </h2>
              <span className="text-[9.5px] text-muted">
                {waitlistQuery.data?.length ?? 0} entries
              </span>
            </div>
            {waitlistQuery.isLoading ? (
              <div className="p-4">
                <div className="skeleton h-24 w-full rounded-lg" />
              </div>
            ) : waitlistQuery.data?.length ? (
              <ul className="divide-y divide-line">
                {waitlistQuery.data.map((entry) => (
                  <li key={entry.id} className="px-4 py-3">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <p className="text-[11.5px] font-semibold text-ink">
                        {entry.name || entry.email}
                      </p>
                      <span className="text-[9px] text-muted">
                        {formatDate(entry.created_at)}
                      </span>
                    </div>
                    <p className="text-[10px] text-muted">
                      {entry.email} · via {entry.source}
                    </p>
                    {entry.note && (
                      <p className="mt-1 max-w-2xl whitespace-pre-wrap text-[10px] leading-4 text-muted">
                        {entry.note}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyRow>Nobody has joined the waitlist yet.</EmptyRow>
            )}
          </section>
        )}

        {tab === "funnel" && (
          <section className="panel mt-5 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-display text-[18px] font-extrabold tracking-[-0.01em] text-ink">
                  Acquisition funnel · 30 days
                </h2>
                <p className="mt-0.5 text-[9.5px] text-muted">
                  Product analytics events recorded by the public pages and
                  signup flow.
                </p>
              </div>
              <button
                type="button"
                onClick={() => void funnelQuery.refetch()}
                className="btn min-h-8 text-[10px]"
              >
                Refresh
              </button>
            </div>

            {funnelQuery.isLoading ? (
              <div className="mt-4 skeleton h-32 w-full rounded-lg" />
            ) : funnelRows.length === 0 ? (
              <p className="mt-4 text-[11.5px] text-muted">
                No analytics events in this window yet.
              </p>
            ) : (
              <ul className="mt-4 space-y-2.5">
                {funnelRows.map((row) => (
                  <li key={row.name}>
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="text-[10.5px] font-medium text-ink">
                        {row.name.replace(/_/g, " ")}
                      </span>
                      <span className="stat-value text-[14px] tabular-nums text-ink">
                        {row.count}
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-muted">
                      <div
                        className="h-full rounded-full bg-court"
                        style={{ width: `${row.width}%` }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
