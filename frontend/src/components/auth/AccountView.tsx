"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  changePassword,
  getAccountSessions,
  revokeAccountSession,
} from "@/lib/api";
import { useAuth } from "./AuthProvider";
import { SectionHeader } from "@/components/ui/SectionHeader";
import { StatusPill } from "@/components/ui/StatusPill";
import { PlanBadge } from "@/components/ui/PlanBadge";

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function formatMoney(cents: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
    }).format(cents / 100);
  } catch {
    return `${(cents / 100).toFixed(2)} ${currency}`;
  }
}

function FeatureRow({
  label,
  included,
  detail,
}: {
  label: string;
  included: boolean;
  detail?: string;
}) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-line py-2 last:border-0">
      <span className="text-[11.5px] text-ink">{label}</span>
      <span
        className={`shrink-0 text-right text-[10.5px] font-medium ${
          included ? "text-ink" : "text-muted"
        }`}
      >
        {detail ?? (included ? "Included" : "Not included")}
      </span>
    </div>
  );
}

export function AccountView() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, setUser, refresh, logout } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [passwordMessage, setPasswordMessage] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const sessionsQuery = useQuery({
    queryKey: ["account", "sessions"],
    queryFn: getAccountSessions,
    enabled: Boolean(user),
  });

  const revokeMutation = useMutation({
    mutationFn: revokeAccountSession,
    onSuccess: async (_data, id) => {
      const current = sessionsQuery.data?.find((row) => row.id === id)?.current;
      if (current) {
        await refresh();
        router.replace("/login");
        return;
      }
      await queryClient.invalidateQueries({ queryKey: ["account", "sessions"] });
    },
  });

  const changePasswordMutation = useMutation({
    mutationFn: () => changePassword(currentPassword, newPassword),
    onSuccess: async (response) => {
      setUser(response.user);
      setCurrentPassword("");
      setNewPassword("");
      setConfirm("");
      setPasswordError(null);
      setPasswordMessage("Password updated. Other sessions were signed out.");
      await queryClient.invalidateQueries({ queryKey: ["account", "sessions"] });
    },
    onError: (error) => {
      setPasswordMessage(null);
      setPasswordError(
        error instanceof ApiError
          ? error.message
          : "Could not change your password."
      );
    },
  });

  if (!user) return null;

  const features = user.plan.features;

  const submitPassword = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setPasswordError(null);
    setPasswordMessage(null);
    if (newPassword.length < 10) {
      setPasswordError("Use at least 10 characters.");
      return;
    }
    if (newPassword !== confirm) {
      setPasswordError("The two passwords do not match.");
      return;
    }
    changePasswordMutation.mutate();
  };

  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[420px] overflow-hidden">
        <div className="court-lines" />
      </div>

      <main className="relative mx-auto w-full max-w-[1180px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6">
        <SectionHeader
          eyebrow="Account settings"
          title={user.name || user.email}
          description={user.email}
          action={<StatusPill status={user.status} />}
        />

        <div className="mt-7 grid gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)] lg:items-start">
          <section className="panel min-w-0 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
              <div>
                <div className="flex items-center gap-2">
                  <p className="text-[9.5px] font-bold uppercase tracking-[0.16em] text-muted">
                    Current plan
                  </p>
                  <PlanBadge planKey={user.plan.key} name={user.plan.name} />
                </div>
                <h2 className="font-display mt-1.5 text-[28px] font-extrabold leading-none tracking-[-0.01em] text-ink">
                  {user.plan.name}
                </h2>
              </div>
              <div className="text-right">
                <p className="stat-value text-[24px] text-ink">
                  {formatMoney(user.plan.price_cents, user.plan.currency)}
                </p>
                <p className="mt-1 text-[9.5px] text-muted">
                  per access period
                </p>
              </div>
            </div>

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
                  <p className="mt-1.5 text-[12px] font-semibold text-ink">
                    {value}
                  </p>
                </div>
              ))}
            </div>

            <div className="px-5 py-4">
              <h3 className="font-display text-[16px] font-extrabold tracking-[-0.01em] text-ink">
                What this plan includes
              </h3>
              <div className="mt-2">
                <FeatureRow
                  label="Game predictions"
                  included={features.game_predictions}
                />
                <FeatureRow
                  label="Player props"
                  included={features.props}
                  detail={
                    features.prop_games == null
                      ? "Full slate"
                      : `${features.prop_games} game per day`
                  }
                />
                <FeatureRow
                  label="Alternate prop lines"
                  included={features.alternate_lines}
                />
                <FeatureRow
                  label="Parlay calculator"
                  included={features.parlay}
                  detail={
                    features.parlay
                      ? `Up to ${features.parlay_max_legs} legs`
                      : "Not included"
                  }
                />
                <FeatureRow
                  label="History"
                  included={features.archive === "full"}
                  detail={
                    features.archive === "full"
                      ? "Full archive"
                      : "Recent seasons"
                  }
                />
                <FeatureRow
                  label="CSV export"
                  included={Boolean(features.export)}
                  detail={
                    typeof features.export === "string"
                      ? features.export === "history"
                        ? "Full history"
                        : "Slate only"
                      : undefined
                  }
                />
                <FeatureRow
                  label="Concurrent sessions"
                  included
                  detail={String(features.max_sessions)}
                />
              </div>
              <p className="mt-3 text-[10.5px] leading-5 text-muted">
                Need a different tier or more time? Contact the administrator;
                plan changes are applied to your account directly.
              </p>
            </div>
          </section>

          <div className="flex min-w-0 flex-col gap-5">
            <section className="panel p-5">
              <h2 className="font-display text-[19px] font-extrabold tracking-[-0.01em] text-ink">
                Change password
              </h2>
              <p className="mt-1 text-[10.5px] leading-5 text-muted">
                Changing your password signs out every other session.
              </p>

              {passwordError && (
                <div
                  role="alert"
                  className="mt-3 rounded-lg border border-signal/25 bg-signal-soft px-2.5 py-2 text-[11px] leading-4 text-signal"
                >
                  {passwordError}
                </div>
              )}
              {passwordMessage && (
                <div className="mt-3 rounded-lg border border-positive/25 bg-positive-soft px-2.5 py-2 text-[11px] leading-4 text-positive">
                  {passwordMessage}
                </div>
              )}

              <form
                onSubmit={submitPassword}
                className="mt-3.5 flex flex-col gap-3"
              >
                <label className="flex flex-col gap-1">
                  <span className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
                    Current password
                  </span>
                  <input
                    type="password"
                    value={currentPassword}
                    onChange={(event) =>
                      setCurrentPassword(event.target.value)
                    }
                    autoComplete="current-password"
                    required
                    className="control w-full"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
                    New password
                  </span>
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(event) => setNewPassword(event.target.value)}
                    autoComplete="new-password"
                    minLength={10}
                    required
                    className="control w-full"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-[9px] font-bold uppercase tracking-[0.14em] text-muted">
                    Confirm new password
                  </span>
                  <input
                    type="password"
                    value={confirm}
                    onChange={(event) => setConfirm(event.target.value)}
                    autoComplete="new-password"
                    minLength={10}
                    required
                    className="control w-full"
                  />
                </label>
                <button
                  type="submit"
                  disabled={changePasswordMutation.isPending}
                  className="btn btn-primary mt-1 w-full"
                >
                  {changePasswordMutation.isPending
                    ? "Updating…"
                    : "Update password"}
                </button>
              </form>
            </section>

            <section className="panel p-5">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display text-[19px] font-extrabold tracking-[-0.01em] text-ink">
                  Active sessions
                </h2>
                <span className="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-muted">
                  Limit {features.max_sessions}
                </span>
              </div>

              {sessionsQuery.isLoading ? (
                <div className="mt-3 flex flex-col gap-2">
                  {Array.from({ length: 2 }).map((_, index) => (
                    <div
                      key={index}
                      className="skeleton h-14 w-full rounded-[10px]"
                    />
                  ))}
                </div>
              ) : sessionsQuery.isError ? (
                <p className="mt-3 text-[11px] text-muted">
                  Could not load sessions.
                </p>
              ) : (
                <ul className="mt-2 flex flex-col divide-y divide-line">
                  {(sessionsQuery.data ?? []).map((session) => (
                    <li
                      key={session.id}
                      className="flex items-start justify-between gap-3 py-2.5"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-[11px] font-medium text-ink">
                          {session.current ? "This device" : "Another device"}
                        </p>
                        <p className="mt-0.5 truncate text-[9.5px] text-muted">
                          {session.user_agent || "Unknown browser"}
                        </p>
                        <p className="text-[9.5px] text-muted">
                          Last seen {formatDate(session.last_seen_at)}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => revokeMutation.mutate(session.id)}
                        disabled={revokeMutation.isPending}
                        className="shrink-0 text-[10px] font-medium text-signal underline-offset-3 hover:underline disabled:opacity-50"
                      >
                        {session.current ? "Sign out" : "Revoke"}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <div className="flex flex-wrap gap-2">
              {user.role === "admin" && (
                <Link href="/admin" className="btn">
                  User management
                </Link>
              )}
              <button
                type="button"
                onClick={() => {
                  try {
                    window.localStorage.removeItem("palaro-tour-v1");
                  } catch {
                    // Storage can be unavailable; the event still opens it.
                  }
                  window.dispatchEvent(new Event("palaro:start-tour"));
                }}
                className="btn"
              >
                Replay product tour
              </button>
              <button
                type="button"
                onClick={() => {
                  void logout().then(() => router.replace("/login"));
                }}
                className="btn"
              >
                Sign out
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
