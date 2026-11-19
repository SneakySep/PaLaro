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
import { AccountMenu } from "./AccountMenu";
import { ThemeToggle } from "@/components/ui/ThemeToggle";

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

function StatusPill({ status }: { status: string }) {
  const tone =
    status === "active"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/20 dark:bg-emerald-500/10 dark:text-emerald-300"
      : status === "expired"
        ? "border-red-200 bg-red-50 text-red-700 dark:border-red-500/20 dark:bg-red-500/10 dark:text-red-300"
        : "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-300";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[9.5px] font-semibold uppercase tracking-[0.08em] ${tone}`}
    >
      {status}
    </span>
  );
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
    <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[440px] overflow-hidden">
        <div className="court-lines" />
      </div>

      <div className="relative flex flex-1 flex-col items-center px-4 pb-16 pt-6 sm:px-8 sm:pt-8">
        <div className="w-full max-w-[1100px]">
          <header className="flex items-center justify-between gap-4 border-b border-line pb-4">
            <div className="flex items-center gap-5">
              <Link
                href="/"
                className="font-display text-[26px] font-semibold leading-none tracking-[-0.01em] text-ink"
                aria-label="PaLaro home"
              >
                PaLaro
              </Link>
              <Link
                href="/"
                className="hidden items-center gap-1 text-[11.5px] font-medium text-muted transition-colors hover:text-ink sm:inline-flex"
              >
                Dashboard
              </Link>
            </div>
            <div className="flex items-center gap-2">
              <ThemeToggle />
              <AccountMenu />
            </div>
          </header>

          <main className="pt-8">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <p className="text-[11px] font-medium text-muted">
                  Account settings
                </p>
                <h1 className="mt-1.5 font-display text-[38px] font-semibold leading-[0.98] tracking-[-0.015em] text-ink sm:text-[44px]">
                  {user.name || user.email}
                </h1>
                <p className="mt-2 text-[12px] text-muted">{user.email}</p>
              </div>
              <StatusPill status={user.status} />
            </div>

            <div className="mt-7 grid gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
              <section className="panel overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
                  <div>
                    <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted">
                      Current plan
                    </p>
                    <h2 className="mt-1 font-display text-[25px] font-semibold leading-none tracking-[-0.01em] text-ink">
                      {user.plan.name}
                    </h2>
                  </div>
                  <div className="text-right">
                    <p className="font-display text-[22px] font-semibold leading-none tabular-nums text-ink">
                      {formatMoney(user.plan.price_cents, user.plan.currency)}
                    </p>
                    <p className="mt-1 text-[10px] text-muted">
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
                      <p className="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-muted">
                        {label}
                      </p>
                      <p className="mt-1 text-[12px] font-medium text-ink">
                        {value}
                      </p>
                    </div>
                  ))}
                </div>

                <div className="px-5 py-4">
                  <h3 className="font-display text-[15px] font-semibold tracking-[-0.01em] text-ink">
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
                    Need a different tier or more time? Contact the
                    administrator; plan changes are applied to your account
                    directly.
                  </p>
                </div>
              </section>

              <div className="flex flex-col gap-5">
                <section className="panel p-5">
                  <h2 className="font-display text-[18px] font-semibold tracking-[-0.01em] text-ink">
                    Change password
                  </h2>
                  <p className="mt-1 text-[10.5px] leading-5 text-muted">
                    Changing your password signs out every other session.
                  </p>

                  {passwordError && (
                    <div
                      role="alert"
                      className="mt-3 rounded-[9px] border border-red-200 bg-red-50 px-2.5 py-2 text-[11px] leading-4 text-red-800 dark:border-red-500/25 dark:bg-red-500/10 dark:text-red-300"
                    >
                      {passwordError}
                    </div>
                  )}
                  {passwordMessage && (
                    <div className="mt-3 rounded-[9px] border border-emerald-200 bg-emerald-50 px-2.5 py-2 text-[11px] leading-4 text-emerald-800 dark:border-emerald-500/25 dark:bg-emerald-500/10 dark:text-emerald-300">
                      {passwordMessage}
                    </div>
                  )}

                  <form
                    onSubmit={submitPassword}
                    className="mt-3 flex flex-col gap-2.5"
                  >
                    <label className="flex flex-col gap-1">
                      <span className="text-[10.5px] font-semibold text-ink">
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
                      <span className="text-[10.5px] font-semibold text-ink">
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
                      <span className="text-[10.5px] font-semibold text-ink">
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
                      className="btn mt-1 w-full"
                    >
                      {changePasswordMutation.isPending
                        ? "Updating…"
                        : "Update password"}
                    </button>
                  </form>
                </section>

                <section className="panel p-5">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="font-display text-[18px] font-semibold tracking-[-0.01em] text-ink">
                      Active sessions
                    </h2>
                    <span className="text-[10px] text-muted">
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
      </div>
    </div>
  );
}
