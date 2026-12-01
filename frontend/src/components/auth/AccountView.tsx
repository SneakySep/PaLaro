"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { QRCodeSVG } from "qrcode.react";
import {
  ApiError,
  changePassword,
  createRecoveryCodes,
  disableTwoFactor,
  enableTwoFactor,
  getAccountSessions,
  revokeAccountSession,
  setupTwoFactor,
} from "@/lib/api";
import type { TwoFactorSetup } from "@/lib/types";
import { useAuth } from "./AuthProvider";
import { BillingPanel } from "./BillingPanel";
import { AccountDataPanel } from "./AccountDataPanel";
import { SectionHeader } from "@/components/ui/SectionHeader";
import { StatusPill } from "@/components/ui/StatusPill";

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

export function AccountView({
  checkoutResult = null,
}: {
  checkoutResult?: "success" | "cancelled" | null;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, setUser, refresh, logout } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [passwordMessage, setPasswordMessage] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [twoFactorSetup, setTwoFactorSetup] = useState<TwoFactorSetup | null>(
    null
  );
  const [twoFactorCode, setTwoFactorCode] = useState("");
  const [twoFactorError, setTwoFactorError] = useState<string | null>(null);
  const [twoFactorMessage, setTwoFactorMessage] = useState<string | null>(
    null
  );
  const [secretCopied, setSecretCopied] = useState(false);
  const [disablePassword, setDisablePassword] = useState("");
  const [disableCode, setDisableCode] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [recoveryError, setRecoveryError] = useState<string | null>(null);
  const [recoveryCopied, setRecoveryCopied] = useState(false);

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

  const setupTwoFactorMutation = useMutation({
    mutationFn: setupTwoFactor,
    onSuccess: (data) => {
      setTwoFactorSetup(data);
      setTwoFactorCode("");
      setTwoFactorError(null);
      setTwoFactorMessage(null);
      setSecretCopied(false);
    },
    onError: (error) => {
      setTwoFactorMessage(null);
      setTwoFactorError(
        error instanceof ApiError
          ? error.message
          : "Could not start two-factor setup."
      );
    },
  });

  const enableTwoFactorMutation = useMutation({
    mutationFn: () => enableTwoFactor(twoFactorCode.trim()),
    onSuccess: (response) => {
      setUser(response.user);
      setTwoFactorSetup(null);
      setTwoFactorCode("");
      setTwoFactorError(null);
      setSecretCopied(false);
      setTwoFactorMessage(
        "Two-factor authentication is enabled. Keep your recovery access safe."
      );
    },
    onError: (error) => {
      setTwoFactorError(
        error instanceof ApiError
          ? error.message
          : "Could not enable two-factor authentication."
      );
    },
  });

  const disableTwoFactorMutation = useMutation({
    mutationFn: () => disableTwoFactor(disablePassword, disableCode.trim()),
    onSuccess: (response) => {
      setUser(response.user);
      setDisablePassword("");
      setDisableCode("");
      setTwoFactorError(null);
      setTwoFactorMessage("Two-factor authentication is disabled.");
    },
    onError: (error) => {
      setTwoFactorError(
        error instanceof ApiError
          ? error.message
          : "Could not disable two-factor authentication."
      );
    },
  });

  const recoveryMutation = useMutation({
    mutationFn: createRecoveryCodes,
    onSuccess: (data) => {
      setRecoveryCodes(data.codes);
      setRecoveryError(null);
      setRecoveryCopied(false);
      setTwoFactorMessage(
        "New recovery codes generated. Previously issued codes no longer work."
      );
    },
    onError: (error) => {
      setRecoveryError(
        error instanceof ApiError
          ? error.message
          : "Could not generate recovery codes."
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
          <div className="flex min-w-0 flex-col gap-5">
            <section className="panel min-w-0 overflow-hidden">
              <BillingPanel checkoutResult={checkoutResult} />
            </section>

            {user.plan.key ? (
              <section className="panel p-5">
                <h2 className="font-display text-[19px] font-extrabold tracking-[-0.01em] text-ink">
                  What this plan includes
                </h2>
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
                <p className="mt-3 text-[10px] leading-4 text-muted">
                  Plan changes take effect after payment is confirmed. Upgrades
                  apply immediately; unused time is not prorated.
                </p>
              </section>
            ) : (
              <section className="panel p-5">
                <p className="eyebrow">Plan features</p>
                <h2 className="font-display mt-2 text-[19px] font-extrabold tracking-[-0.01em] text-ink">
                  No plan selected
                </h2>
                <p className="mt-2 text-[11px] leading-5 text-muted">
                  Every plan includes the full game board. Choose Starter, Pro,
                  or Elite above to unlock predictions, player props, and the
                  parlay lab.
                </p>
                <div className="mt-4">
                  <Link
                    href="/pricing"
                    className="btn btn-primary min-h-9 text-[10.5px]"
                  >
                    Compare plans
                  </Link>
                </div>
              </section>
            )}
          </div>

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
                <div
                  role="status"
                  className="mt-3 rounded-lg border border-positive/25 bg-positive-soft px-2.5 py-2 text-[11px] leading-4 text-positive"
                >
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
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="font-display text-[19px] font-extrabold tracking-[-0.01em] text-ink">
                    Two-factor authentication
                  </h2>
                  <p className="mt-1 text-[10.5px] leading-5 text-muted">
                    Require a six-digit code from an authenticator app at
                    sign-in.
                  </p>
                </div>
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 text-[8.5px] font-bold uppercase tracking-[0.1em] ${
                    user.two_factor_enabled
                      ? "border-positive/25 bg-positive-soft text-positive"
                      : "border-line bg-surface-muted text-muted"
                  }`}
                >
                  {user.two_factor_enabled ? "Enabled" : "Off"}
                </span>
              </div>

              {twoFactorError && (
                <div
                  role="alert"
                  className="mt-3 rounded-lg border border-signal/25 bg-signal-soft px-2.5 py-2 text-[11px] leading-4 text-signal"
                >
                  {twoFactorError}
                </div>
              )}
              {twoFactorMessage && (
                <div
                  role="status"
                  className="mt-3 rounded-lg border border-positive/25 bg-positive-soft px-2.5 py-2 text-[11px] leading-4 text-positive"
                >
                  {twoFactorMessage}
                </div>
              )}

              {user.two_factor_enabled ? (
                user.two_factor_required ? (
                  <p className="mt-3 rounded-lg border border-gold/30 bg-gold-soft px-2.5 py-2 text-[10px] leading-4 text-gold">
                    Required for administrator accounts. It cannot be turned
                    off while this policy is active.
                  </p>
                ) : (
                  <form
                    onSubmit={(event) => {
                      event.preventDefault();
                      setTwoFactorError(null);
                      setTwoFactorMessage(null);
                      disableTwoFactorMutation.mutate();
                    }}
                    className="mt-3 flex flex-col gap-2.5"
                  >
                    <p className="text-[10px] leading-4 text-muted">
                      To turn it off, confirm your password and a current code.
                    </p>
                    <input
                      type="password"
                      value={disablePassword}
                      onChange={(event) =>
                        setDisablePassword(event.target.value)
                      }
                      autoComplete="current-password"
                      required
                      placeholder="Current password"
                      aria-label="Current password"
                      className="control w-full"
                    />
                    <input
                      type="text"
                      inputMode="numeric"
                      pattern="[0-9]*"
                      maxLength={6}
                      value={disableCode}
                      onChange={(event) =>
                        setDisableCode(event.target.value.replace(/\D/g, ""))
                      }
                      required
                      placeholder="Six-digit code"
                      aria-label="Six-digit authentication code"
                      className="control w-full text-center font-mono tracking-[0.3em]"
                    />
                    <button
                      type="submit"
                      disabled={
                        disableTwoFactorMutation.isPending ||
                        disableCode.length !== 6
                      }
                      className="btn w-full text-signal"
                    >
                      {disableTwoFactorMutation.isPending
                        ? "Disabling…"
                        : "Disable two-factor"}
                    </button>
                  </form>
                )
              ) : twoFactorSetup ? (
                <div className="mt-3 rounded-lg border border-line bg-surface-muted/25 p-3">
                  <p className="text-[10.5px] leading-5 text-ink">
                    1. Scan the code with your authenticator app, or add the
                    secret manually.
                  </p>
                  <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-start">
                    <div className="w-fit rounded-lg bg-white p-2.5">
                      <QRCodeSVG
                        value={twoFactorSetup.otpauth_uri}
                        size={128}
                        level="M"
                        marginSize={0}
                        title="PaLaro two-factor setup QR code"
                      />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-[10px] leading-4 text-muted">
                        Can&apos;t scan? Copy the secret and paste it into your
                        app.
                      </p>
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <span className="break-all rounded-md border border-line bg-surface px-2.5 py-2 font-mono text-[11px] leading-5 text-ink">
                          {twoFactorSetup.secret}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            void navigator.clipboard
                              .writeText(twoFactorSetup.secret)
                              .then(() => setSecretCopied(true))
                              .catch(() =>
                                setTwoFactorError(
                                  "Could not copy automatically. Select the secret and copy it manually."
                                )
                              );
                          }}
                          className="btn min-h-11 px-3 text-[10px] lg:min-h-7"
                        >
                          {secretCopied ? "Copied" : "Copy secret"}
                        </button>
                      </div>
                      <a
                        href={twoFactorSetup.otpauth_uri}
                        className="text-link mt-2 block break-all text-[10px] leading-4"
                      >
                        Open in your authenticator app
                      </a>
                    </div>
                  </div>
                  <p className="mt-3 text-[10.5px] leading-5 text-ink">
                    2. Enter the current six-digit code to finish.
                  </p>
                  <input
                    type="text"
                    inputMode="numeric"
                    pattern="[0-9]*"
                    maxLength={6}
                    value={twoFactorCode}
                    onChange={(event) =>
                      setTwoFactorCode(event.target.value.replace(/\D/g, ""))
                    }
                    autoFocus
                    placeholder="123456"
                    aria-label="Six-digit authentication code"
                    className="control mt-1.5 w-full text-center font-mono tracking-[0.3em]"
                  />
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      onClick={() => enableTwoFactorMutation.mutate()}
                      disabled={
                        enableTwoFactorMutation.isPending ||
                        twoFactorCode.length !== 6
                      }
                      className="btn btn-primary flex-1"
                    >
                      {enableTwoFactorMutation.isPending
                        ? "Enabling…"
                        : "Enable two-factor"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setTwoFactorSetup(null);
                        setTwoFactorCode("");
                        setSecretCopied(false);
                      }}
                      className="btn btn-ghost"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-3">
                  {user.two_factor_required && (
                    <p className="mb-2 rounded-lg border border-gold/30 bg-gold-soft px-2.5 py-2 text-[10px] leading-4 text-gold">
                      Your admin workspace stays locked until two-factor is
                      enabled.
                    </p>
                  )}
                  <button
                    type="button"
                    onClick={() => setupTwoFactorMutation.mutate()}
                    disabled={setupTwoFactorMutation.isPending}
                    className="btn w-full"
                  >
                    {setupTwoFactorMutation.isPending
                      ? "Preparing…"
                      : "Set up two-factor"}
                  </button>
                </div>
              )}

              {user.two_factor_enabled && (
                <div className="mt-3 border-t border-line pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-[11px] font-semibold text-ink">
                        Recovery codes
                      </p>
                      <p className="mt-0.5 text-[9.5px] leading-4 text-muted">
                        Single-use codes for when you lose your authenticator.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setRecoveryError(null);
                        recoveryMutation.mutate();
                      }}
                      disabled={recoveryMutation.isPending}
                      className="btn min-h-9 text-[10.5px]"
                    >
                      {recoveryMutation.isPending
                        ? "Generating…"
                        : recoveryCodes
                          ? "Replace codes"
                          : "Generate codes"}
                    </button>
                  </div>

                  {recoveryError && (
                    <p role="alert" className="mt-2 text-[10px] text-signal">
                      {recoveryError}
                    </p>
                  )}

                  {recoveryCodes && (
                    <div className="mt-2 rounded-lg border border-line bg-surface-muted/25 p-3">
                      <p className="text-[9.5px] leading-4 text-muted">
                        Save these somewhere safe. Each code works once and the
                        list is shown only this time.
                      </p>
                      <div className="mt-2 grid grid-cols-2 gap-1.5">
                        {recoveryCodes.map((code) => (
                          <code
                            key={code}
                            className="rounded-md border border-line bg-surface px-2 py-1.5 text-center font-mono text-[11px] tracking-[0.04em] text-ink"
                          >
                            {code}
                          </code>
                        ))}
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          void navigator.clipboard
                            .writeText(recoveryCodes.join("\n"))
                            .then(() => setRecoveryCopied(true))
                            .catch(() =>
                              setRecoveryError(
                                "Could not copy automatically. Select the codes and copy them manually."
                              )
                            );
                        }}
                        className="btn mt-2 min-h-9 w-full text-[10.5px]"
                      >
                        {recoveryCopied ? "Copied" : "Copy all codes"}
                      </button>
                    </div>
                  )}
                </div>
              )}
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

            <AccountDataPanel />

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
