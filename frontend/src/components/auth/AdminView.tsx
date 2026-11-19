"use client";

import { FormEvent, useDeferredValue, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  changeAdminUserPlan,
  createAdminUser,
  extendAdminUser,
  getAdminPlans,
  getAdminUsers,
  getAuditEvents,
  reactivateAdminUser,
  reissueAdminInvite,
  resetAdminPassword,
  revokeAdminUserSessions,
  suspendAdminUser,
} from "@/lib/api";
import type {
  AdminAccount,
  InviteResponse,
  Plan,
} from "@/lib/types";
import { useAuth } from "./AuthProvider";
import { AccountMenu } from "./AccountMenu";
import { ThemeToggle } from "@/components/ui/ThemeToggle";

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
        : status === "suspended"
          ? "border-red-200 bg-red-50 text-red-700 dark:border-red-500/20 dark:bg-red-500/10 dark:text-red-300"
          : "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-300";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.08em] ${tone}`}
    >
      {status}
    </span>
  );
}

interface InviteLink {
  email: string;
  url: string;
  expiresAt: string;
}

type AdminAction =
  | { kind: "extend"; id: number }
  | { kind: "plan"; id: number; planKey: string }
  | { kind: "suspend"; id: number; reason: string }
  | { kind: "reactivate"; id: number }
  | { kind: "reset"; id: number }
  | { kind: "invite"; id: number }
  | { kind: "revoke"; id: number };

function inviteLink(response: InviteResponse): InviteLink {
  return {
    email: response.user.email,
    url: `${window.location.origin}/activate?token=${encodeURIComponent(
      response.invite_token
    )}`,
    expiresAt: response.invite_expires_at,
  };
}

export function AdminView() {
  const { user, isAdmin } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);
  const [statusFilter, setStatusFilter] = useState("");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [planKey, setPlanKey] = useState("pro");
  const [days, setDays] = useState("30");
  const [notes, setNotes] = useState("");
  const [invite, setInvite] = useState<InviteLink | null>(null);
  const [copied, setCopied] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const plansQuery = useQuery({
    queryKey: ["admin", "plans"],
    queryFn: getAdminPlans,
    enabled: isAdmin,
  });
  const usersQuery = useQuery({
    queryKey: ["admin", "users", deferredSearch, statusFilter],
    queryFn: () => getAdminUsers(deferredSearch, statusFilter || undefined),
    enabled: isAdmin,
  });
  const auditQuery = useQuery({
    queryKey: ["admin", "audit"],
    queryFn: () => getAuditEvents(20),
    enabled: isAdmin,
  });

  const refreshAdmin = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] }),
      queryClient.invalidateQueries({ queryKey: ["admin", "audit"] }),
      queryClient.invalidateQueries({ queryKey: ["admin", "plans"] }),
    ]);
  };

  const createMutation = useMutation({
    mutationFn: createAdminUser,
    onSuccess: async (response) => {
      setInvite(inviteLink(response));
      setCopied(false);
      setActionError(null);
      setEmail("");
      setName("");
      setNotes("");
      await refreshAdmin();
    },
    onError: (error) => {
      setActionError(
        error instanceof ApiError ? error.message : "Could not create account."
      );
    },
  });

  const actionMutation = useMutation({
    mutationFn: async (action: AdminAction) => {
      switch (action.kind) {
        case "extend":
          return extendAdminUser(action.id, 30);
        case "plan":
          return changeAdminUserPlan(action.id, action.planKey);
        case "suspend":
          return suspendAdminUser(action.id, action.reason);
        case "reactivate":
          return reactivateAdminUser(action.id);
        case "reset":
          return resetAdminPassword(action.id);
        case "invite":
          return reissueAdminInvite(action.id);
        case "revoke":
          return revokeAdminUserSessions(action.id);
      }
    },
    onSuccess: async (response) => {
      setActionError(null);
      if (
        response &&
        typeof response === "object" &&
        "invite_token" in response
      ) {
        setInvite(inviteLink(response as InviteResponse));
        setCopied(false);
      }
      await refreshAdmin();
    },
    onError: (error) => {
      setActionError(
        error instanceof ApiError ? error.message : "That action failed."
      );
    },
  });

  const submitCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setActionError(null);
    const parsedDays = Number(days);
    if (!Number.isFinite(parsedDays) || parsedDays < 1) {
      setActionError("Access duration must be at least one day.");
      return;
    }
    createMutation.mutate({
      email: email.trim(),
      name: name.trim(),
      plan_key: planKey,
      days: Math.floor(parsedDays),
      notes: notes.trim(),
    });
  };

  const copyInvite = async () => {
    if (!invite) return;
    try {
      await navigator.clipboard.writeText(invite.url);
      setCopied(true);
    } catch {
      setActionError("Could not copy automatically; select the link manually.");
    }
  };

  const plans: Plan[] = plansQuery.data ?? [];
  const users: AdminAccount[] = usersQuery.data ?? [];

  if (!isAdmin) {
    return (
      <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
        <div className="relative flex flex-1 items-center justify-center px-4 py-16">
          <div className="panel w-full max-w-md p-7 text-center">
            <h1 className="font-display text-[28px] font-semibold text-ink">
              Administrator only
            </h1>
            <p className="mt-2 text-[12px] leading-6 text-muted">
              This area manages billing access and invitations. Your account
              does not have the admin role.
            </p>
            <Link href="/" className="btn mt-5">
              Back to dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[440px] overflow-hidden">
        <div className="court-lines" />
      </div>

      <div className="relative flex flex-1 flex-col items-center px-4 pb-16 pt-6 sm:px-8 sm:pt-8">
        <div className="w-full max-w-[1360px]">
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
                  Admin workspace
                </p>
                <h1 className="mt-1.5 font-display text-[38px] font-semibold leading-[0.98] tracking-[-0.015em] text-ink sm:text-[44px]">
                  Users and access
                </h1>
                <p className="mt-2 max-w-xl text-[12px] leading-6 text-muted">
                  Create accounts, set a plan and an access window, then send
                  the single-use activation link. Sessions are revoked
                  server-side when access is suspended or reset.
                </p>
              </div>
              <div className="flex items-center gap-2 text-[10.5px] text-muted">
                <span>{users.length} listed</span>
                <span aria-hidden="true">·</span>
                <span>{plans.length} plans</span>
              </div>
            </div>

            {actionError && (
              <div
                role="alert"
                className="mt-5 rounded-[10px] border border-red-200 bg-red-50 px-3 py-2.5 text-[11.5px] leading-5 text-red-800 dark:border-red-500/25 dark:bg-red-500/10 dark:text-red-300"
              >
                {actionError}
              </div>
            )}

            {invite && (
              <section className="mt-5 rounded-[12px] border border-signal/25 bg-signal-soft p-4 dark:border-signal/30">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-signal">
                      Single-use activation link
                    </p>
                    <p className="mt-1 text-[11.5px] font-medium text-ink">
                      Send this to {invite.email}. It expires{" "}
                      {formatDateTime(invite.expiresAt)} and can only be used
                      once.
                    </p>
                    <p className="mt-2 break-all rounded-[8px] border border-line bg-surface px-2.5 py-2 font-mono text-[10px] leading-5 text-ink">
                      {invite.url}
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <button type="button" onClick={copyInvite} className="btn">
                      {copied ? "Copied" : "Copy link"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setInvite(null)}
                      className="btn"
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              </section>
            )}

            <div className="mt-6 grid gap-5 xl:grid-cols-[360px_minmax(0,1fr)] xl:items-start">
              <div className="flex flex-col gap-5">
                <section className="panel p-5">
                  <h2 className="font-display text-[20px] font-semibold leading-none tracking-[-0.01em] text-ink">
                    Create account
                  </h2>
                  <p className="mt-2 text-[10.5px] leading-5 text-muted">
                    The account starts pending. The customer activates it with
                    the link returned here.
                  </p>

                  <form
                    onSubmit={submitCreate}
                    className="mt-4 flex flex-col gap-2.5"
                  >
                    <label className="flex flex-col gap-1">
                      <span className="text-[10.5px] font-semibold text-ink">
                        Email
                      </span>
                      <input
                        type="email"
                        value={email}
                        onChange={(event) => setEmail(event.target.value)}
                        required
                        placeholder="customer@example.com"
                        className="control w-full"
                      />
                    </label>
                    <label className="flex flex-col gap-1">
                      <span className="text-[10.5px] font-semibold text-ink">
                        Name
                      </span>
                      <input
                        type="text"
                        value={name}
                        onChange={(event) => setName(event.target.value)}
                        placeholder="Customer name"
                        className="control w-full"
                      />
                    </label>
                    <div className="grid grid-cols-[minmax(0,1fr)_96px] gap-2">
                      <label className="flex flex-col gap-1">
                        <span className="text-[10.5px] font-semibold text-ink">
                          Plan
                        </span>
                        <select
                          value={planKey}
                          onChange={(event) => setPlanKey(event.target.value)}
                          className="control select-control w-full"
                        >
                          {plans.map((plan) => (
                            <option key={plan.key} value={plan.key}>
                              {plan.name} —{" "}
                              {formatMoney(plan.price_cents, plan.currency)}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="flex flex-col gap-1">
                        <span className="text-[10.5px] font-semibold text-ink">
                          Days
                        </span>
                        <input
                          type="number"
                          min={1}
                          max={3650}
                          value={days}
                          onChange={(event) => setDays(event.target.value)}
                          className="control w-full tabular-nums"
                        />
                      </label>
                    </div>
                    <label className="flex flex-col gap-1">
                      <span className="text-[10.5px] font-semibold text-ink">
                        Internal notes
                      </span>
                      <textarea
                        value={notes}
                        onChange={(event) => setNotes(event.target.value)}
                        rows={2}
                        placeholder="Payment reference, special terms…"
                        className="control w-full resize-y py-2"
                      />
                    </label>
                    <button
                      type="submit"
                      disabled={createMutation.isPending || plans.length === 0}
                      className="mt-1 inline-flex min-h-10 items-center justify-center rounded-[10px] bg-ink px-4 text-[12px] font-semibold text-canvas transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {createMutation.isPending
                        ? "Creating…"
                        : "Create and generate invite"}
                    </button>
                  </form>
                </section>

                <section className="panel overflow-hidden">
                  <div className="border-b border-line px-4 py-3">
                    <h2 className="font-display text-[16px] font-semibold tracking-[-0.01em] text-ink">
                      Recent activity
                    </h2>
                  </div>
                  {auditQuery.isLoading ? (
                    <div className="flex flex-col gap-2 p-3">
                      {Array.from({ length: 5 }).map((_, index) => (
                        <div
                          key={index}
                          className="skeleton h-9 w-full rounded-[8px]"
                        />
                      ))}
                    </div>
                  ) : auditQuery.data?.length ? (
                    <ul className="divide-y divide-line">
                      {auditQuery.data.map((event) => (
                        <li key={event.id} className="px-4 py-2.5">
                          <div className="flex items-baseline justify-between gap-2">
                            <p className="text-[11px] font-medium text-ink">
                              {event.action.replaceAll("_", " ")}
                            </p>
                            <span className="shrink-0 text-[9px] text-muted">
                              {formatDateTime(event.created_at)}
                            </span>
                          </div>
                          <p className="mt-0.5 truncate text-[9.5px] text-muted">
                            {event.actor ?? "system"} →{" "}
                            {event.target ?? "—"}
                          </p>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="px-4 py-5 text-[11px] text-muted">
                      No activity recorded yet.
                    </p>
                  )}
                </section>
              </div>

              <section className="panel overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
                  <h2 className="font-display text-[19px] font-semibold tracking-[-0.01em] text-ink">
                    Accounts
                  </h2>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="search"
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                      placeholder="Search email or name…"
                      className="control w-56"
                    />
                    <select
                      value={statusFilter}
                      onChange={(event) => setStatusFilter(event.target.value)}
                      className="control select-control"
                      aria-label="Filter by stored status"
                    >
                      <option value="">All stored statuses</option>
                      <option value="active">Active</option>
                      <option value="pending">Pending</option>
                      <option value="suspended">Suspended</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => void usersQuery.refetch()}
                      className="btn"
                    >
                      Refresh
                    </button>
                  </div>
                </div>

                {usersQuery.isLoading ? (
                  <div className="flex flex-col gap-2 p-4">
                    {Array.from({ length: 6 }).map((_, index) => (
                      <div
                        key={index}
                        className="skeleton h-16 w-full rounded-[10px]"
                      />
                    ))}
                  </div>
                ) : usersQuery.isError ? (
                  <p className="px-4 py-6 text-[12px] text-muted">
                    Could not load accounts.
                  </p>
                ) : users.length === 0 ? (
                  <p className="px-4 py-6 text-[12px] text-muted">
                    No accounts match this filter.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[800px] border-collapse text-left">
                      <thead>
                        <tr className="border-b border-line bg-surface-muted/35 text-[9.5px] uppercase tracking-[0.1em] text-muted">
                          <th className="px-4 py-2.5 font-semibold">Account</th>
                          <th className="px-3 py-2.5 font-semibold">Plan</th>
                          <th className="px-3 py-2.5 font-semibold">Access</th>
                          <th className="px-3 py-2.5 font-semibold">Sessions</th>
                          <th className="px-3 py-2.5 font-semibold">Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {users.map((account) => (
                          <tr
                            key={account.id}
                            className="border-b border-line align-top last:border-0"
                          >
                            <td className="px-4 py-3">
                              <div className="flex flex-col gap-1">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="text-[11.5px] font-semibold text-ink">
                                    {account.name || account.email}
                                  </span>
                                  <StatusPill status={account.status} />
                                  {account.role === "admin" && (
                                    <span className="rounded-full border border-line px-1.5 py-0.5 text-[8.5px] font-semibold uppercase tracking-[0.08em] text-muted">
                                      Admin
                                    </span>
                                  )}
                                </div>
                                <span className="text-[10px] text-muted">
                                  {account.email}
                                </span>
                                <span className="text-[9px] text-muted">
                                  Created {formatDate(account.created_at)}
                                </span>
                              </div>
                            </td>
                            <td className="px-3 py-3">
                              <select
                                value={account.plan.key}
                                onChange={(event) =>
                                  actionMutation.mutate({
                                    kind: "plan",
                                    id: account.id,
                                    planKey: event.target.value,
                                  })
                                }
                                disabled={actionMutation.isPending}
                                aria-label={`Plan for ${account.email}`}
                                className="control select-control min-h-8 w-full max-w-[118px] text-[10.5px]"
                              >
                                {plans.map((plan) => (
                                  <option key={plan.key} value={plan.key}>
                                    {plan.name}
                                  </option>
                                ))}
                              </select>
                              <p className="mt-1 text-[9px] text-muted">
                                {formatMoney(
                                  account.plan.price_cents,
                                  account.plan.currency
                                )}
                              </p>
                            </td>
                            <td className="px-3 py-3">
                              <p className="text-[10.5px] font-medium tabular-nums text-ink">
                                {account.days_remaining == null
                                  ? "No expiry"
                                  : `${account.days_remaining} days left`}
                              </p>
                              <p className="text-[9px] text-muted">
                                Ends {formatDate(account.access_expires_at)}
                              </p>
                              <button
                                type="button"
                                onClick={() =>
                                  actionMutation.mutate({
                                    kind: "extend",
                                    id: account.id,
                                  })
                                }
                                disabled={actionMutation.isPending}
                                className="mt-1 text-[9.5px] font-medium text-link disabled:opacity-50"
                              >
                                Extend +30 days
                              </button>
                            </td>
                            <td className="px-3 py-3">
                              <p className="text-[10.5px] font-medium tabular-nums text-ink">
                                {account.active_sessions}
                              </p>
                              <p className="text-[9px] text-muted">
                                Last login {formatDate(account.last_login_at)}
                              </p>
                              <button
                                type="button"
                                onClick={() => {
                                  if (
                                    window.confirm(
                                      `Revoke every session for ${account.email}?`
                                    )
                                  ) {
                                    actionMutation.mutate({
                                      kind: "revoke",
                                      id: account.id,
                                    });
                                  }
                                }}
                                disabled={actionMutation.isPending}
                                className="mt-1 text-[9.5px] font-medium text-muted underline-offset-3 hover:text-ink hover:underline disabled:opacity-50"
                              >
                                Revoke sessions
                              </button>
                            </td>
                            <td className="px-3 py-3">
                              <div className="flex flex-wrap gap-1.5">
                                <button
                                  type="button"
                                  onClick={() =>
                                    actionMutation.mutate({
                                      kind: "invite",
                                      id: account.id,
                                    })
                                  }
                                  disabled={actionMutation.isPending}
                                  className="btn min-h-7 px-2 text-[9.5px]"
                                >
                                  New invite
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (
                                      window.confirm(
                                        `Reset the password for ${account.email}? All sessions will be signed out.`
                                      )
                                    ) {
                                      actionMutation.mutate({
                                        kind: "reset",
                                        id: account.id,
                                      });
                                    }
                                  }}
                                  disabled={actionMutation.isPending}
                                  className="btn min-h-7 px-2 text-[9.5px]"
                                >
                                  Reset password
                                </button>
                                {account.status === "suspended" ? (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      actionMutation.mutate({
                                        kind: "reactivate",
                                        id: account.id,
                                      })
                                    }
                                    disabled={actionMutation.isPending}
                                    className="btn min-h-7 px-2 text-[9.5px]"
                                  >
                                    Reactivate
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      const reason = window.prompt(
                                        `Reason for suspending ${account.email}? (optional)`,
                                        ""
                                      );
                                      if (reason === null) return;
                                      actionMutation.mutate({
                                        kind: "suspend",
                                        id: account.id,
                                        reason,
                                      });
                                    }}
                                    disabled={
                                      actionMutation.isPending ||
                                      account.id === user?.id
                                    }
                                    title={
                                      account.id === user?.id
                                        ? "You cannot suspend your own account"
                                        : undefined
                                    }
                                    className="btn min-h-7 border-red-200 px-2 text-[9.5px] text-red-700 hover:bg-red-50 disabled:opacity-35 dark:border-red-500/25 dark:text-red-300 dark:hover:bg-red-500/10"
                                  >
                                    Suspend
                                  </button>
                                )}
                              </div>
                              {account.notes && (
                                <p className="mt-1.5 max-w-[240px] whitespace-pre-wrap text-[9px] leading-4 text-muted">
                                  {account.notes}
                                </p>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>

            <section className="mt-5 grid gap-4 md:grid-cols-3">
              {plans.map((plan) => (
                <div key={plan.key} className="panel p-4">
                  <div className="flex items-baseline justify-between gap-2">
                    <h3 className="font-display text-[19px] font-semibold text-ink">
                      {plan.name}
                    </h3>
                    <span className="font-display text-[16px] font-semibold tabular-nums text-ink">
                      {formatMoney(plan.price_cents, plan.currency)}
                    </span>
                  </div>
                  <p className="mt-2 text-[10.5px] leading-5 text-muted">
                    {plan.features.props
                      ? plan.features.prop_games == null
                        ? "Full props slate"
                        : `${plan.features.prop_games} props game per day`
                      : "Game predictions only"}
                    {plan.features.parlay
                      ? ` · parlay up to ${plan.features.parlay_max_legs} legs`
                      : " · no parlay"}
                    {plan.features.archive === "full"
                      ? " · full history"
                      : " · recent history"}
                  </p>
                  <p className="mt-1 text-[9.5px] text-muted">
                    {plan.features.max_sessions} concurrent session
                    {plan.features.max_sessions === 1 ? "" : "s"}
                  </p>
                </div>
              ))}
            </section>
          </main>
        </div>
      </div>
    </div>
  );
}
