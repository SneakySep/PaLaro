"use client";

import { useQuery } from "@tanstack/react-query";
import { getAdminHealth } from "@/lib/api";
import type { AdminHealthStatus, AdminSystemHealth } from "@/lib/types";

const TONE: Record<
  AdminHealthStatus,
  { dot: string; text: string; tag: string; label: string }
> = {
  ok: {
    dot: "bg-positive",
    text: "text-positive",
    tag: "border-positive/25 bg-positive-soft text-positive",
    label: "Healthy",
  },
  warning: {
    dot: "bg-gold",
    text: "text-gold",
    tag: "border-gold/30 bg-gold-soft text-gold",
    label: "Warning",
  },
  error: {
    dot: "bg-signal",
    text: "text-signal",
    tag: "border-signal/25 bg-signal-soft text-signal",
    label: "Error",
  },
};

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function formatTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
}

function HealthTag({ status }: { status: AdminHealthStatus }) {
  const tone = TONE[status] ?? TONE.warning;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-bold uppercase tracking-[0.1em] ${tone.tag}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${tone.dot}`} aria-hidden="true" />
      {tone.label}
    </span>
  );
}

function HealthCard({
  label,
  status,
  detail,
  meta,
}: {
  label: string;
  status: AdminHealthStatus;
  detail: string;
  meta: string;
}) {
  const tone = TONE[status] ?? TONE.warning;
  return (
    <div className="rounded-xl border border-line bg-surface-muted/30 p-3.5">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
          {label}
        </p>
        <span
          className={`inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-[0.08em] ${tone.text}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${tone.dot}`} aria-hidden="true" />
          {tone.label}
        </span>
      </div>
      <p className="mt-2 text-[11.5px] font-medium leading-5 text-ink">
        {detail}
      </p>
      <p className="mt-1 text-[11px] leading-4 text-muted">{meta}</p>
    </div>
  );
}

function PanelSkeleton() {
  return (
    <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
      {Array.from({ length: 6 }).map((_, index) => (
        <div key={index} className="rounded-xl border border-line p-3.5">
          <div className="skeleton h-2.5 w-16 rounded" />
          <div className="skeleton mt-3 h-3 w-full rounded" />
          <div className="skeleton mt-2 h-3 w-2/3 rounded" />
        </div>
      ))}
    </div>
  );
}

/** Freshness and quota checks for every pipeline the admin depends on. */
export function AdminHealthPanel() {
  const query = useQuery({
    queryKey: ["admin", "health"],
    queryFn: getAdminHealth,
    refetchInterval: 60_000,
  });
  const health: AdminSystemHealth | undefined = query.data;

  return (
    <section className="panel mt-5 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div>
            <p className="eyebrow">Operations</p>
            <h2 className="font-display mt-1 text-[22px] font-extrabold tracking-[-0.01em] text-ink">
              System health
            </h2>
          </div>
          {health && <HealthTag status={health.overall} />}
        </div>
        <div className="flex items-center gap-2 text-[11px] text-muted">
          {health && <span>Checked {formatTime(health.generated_at)}</span>}
          <button
            type="button"
            onClick={() => void query.refetch()}
            disabled={query.isFetching}
            className="btn min-h-7 px-2 text-[11px]"
          >
            {query.isFetching ? "Checking…" : "Refresh"}
          </button>
        </div>
      </div>

      {query.isLoading ? (
        <PanelSkeleton />
      ) : query.isError || !health ? (
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-5">
          <p className="text-[11.5px] text-muted">
            Could not read pipeline health.
          </p>
          <button
            type="button"
            onClick={() => void query.refetch()}
            className="btn min-h-7 px-2 text-[11px]"
          >
            Try again
          </button>
        </div>
      ) : (
        <>
          <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
            <HealthCard
              label="Slate"
              status={health.scoreboard.status}
              detail={health.scoreboard.detail}
              meta={
                health.scoreboard.next_game_date
                  ? `Next game ${formatDate(
                      health.scoreboard.next_game_date
                    )} · ${health.scoreboard.finals_last_7_days} finals in 7d`
                  : `No upcoming games · ${health.scoreboard.finals_last_7_days} finals in 7d`
              }
            />
            <HealthCard
              label="Odds pipeline"
              status={health.odds.status}
              detail={health.odds.detail}
              meta={`Snapshot ${formatDate(
                health.odds.generated_at
              )} · ${health.odds.stored} stored`}
            />
            <HealthCard
              label="Scheduler"
              status={health.scheduler.status}
              detail={health.scheduler.detail}
              meta={`Last start ${formatDate(
                health.scheduler.last_started_at
              )} ${formatTime(health.scheduler.last_started_at)}`}
            />
            <HealthCard
              label="Models"
              status={health.models.status}
              detail={health.models.detail}
              meta={`Game AUC ${
                health.models.game.roc_auc ?? "—"
              } · player availability AUC ${
                health.models.player.availability_roc_auc ?? "—"
              }`}
            />
            <HealthCard
              label="Email outbox"
              status={health.email.status}
              detail={health.email.detail}
              meta={`${health.email.sent_24h} sent in 24h · ${
                health.email.smtp_configured
                  ? "SMTP configured"
                  : "SMTP not configured"
              }`}
            />
            <HealthCard
              label="Billing"
              status={health.billing.status}
              detail={health.billing.detail}
              meta={`${health.billing.active_subscriptions} active · ${health.billing.past_due_subscriptions} past due · ${health.billing.failed_refunds} failed refunds`}
            />
          </div>

          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-line bg-surface-muted/25 px-4 py-2.5 text-[11px] text-muted">
            <span>
              <strong className="font-semibold text-ink">
                {health.accounts.active}
              </strong>{" "}
              active
            </span>
            <span>
              <strong className="font-semibold text-gold">
                {health.accounts.expiring_7d}
              </strong>{" "}
              expiring within 7d
            </span>
            <span>
              <strong className="font-semibold text-ink">
                {health.accounts.pending}
              </strong>{" "}
              pending
            </span>
            <span>
              <strong className="font-semibold text-signal">
                {health.accounts.suspended}
              </strong>{" "}
              suspended
            </span>
            <span>
              <strong className="font-semibold text-ink">
                {health.accounts.expired}
              </strong>{" "}
              expired
            </span>
            <span className="ml-auto">
              {health.accounts.total} account
              {health.accounts.total === 1 ? "" : "s"} total
            </span>
          </div>
        </>
      )}
    </section>
  );
}
