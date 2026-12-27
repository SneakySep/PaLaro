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
  getAdminSettings,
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
import { SectionHeader } from "@/components/ui/SectionHeader";
import { StatusPill } from "@/components/ui/StatusPill";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { AdminHealthPanel } from "@/components/admin/AdminHealthPanel";
import { AdminRevenueView } from "@/components/admin/AdminRevenueView";
import { AdminUserDrawer } from "@/components/admin/AdminUserDrawer";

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

interface InviteLink {
  email: string;
  url: string;
  expiresAt: string;
  emailSent?: boolean;
  emailQueued?: boolean;
  emailError?: string | null;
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
    emailSent: response.email_sent,
    emailQueued: response.email_queued,
    emailError: response.email_error,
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
  const [sendEmail, setSendEmail] = useState(true);
  const [invite, setInvite] = useState<InviteLink | null>(null);
  const [copied, setCopied] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [selectedUserId, setSelectedUserId] = useState<number | null>(null);
  const [view, setView] = useState<"access" | "revenue">("access");
  const [confirmAction, setConfirmAction] = useState<{
    kind: "suspend" | "reset" | "revoke";
    id: number;
    email: string;
  } | null>(null);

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
  const settingsQuery = useQuery({
    queryKey: ["admin", "settings"],
    queryFn: getAdminSettings,
    enabled: isAdmin,
  });
  const emailConfigured = settingsQuery.data?.email_configured ?? false;
  const twoFactorGate =
    (settingsQuery.error instanceof ApiError &&
      settingsQuery.error.code === "admin_2fa_required") ||
    (usersQuery.error instanceof ApiError &&
      usersQuery.error.code === "admin_2fa_required");

  const refreshAdmin = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] }),
      queryClient.invalidateQueries({ queryKey: ["admin", "audit"] }),
      queryClient.invalidateQueries({ queryKey: ["admin", "plans"] }),
      queryClient.invalidateQueries({ queryKey: ["admin", "health"] }),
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
          return resetAdminPassword(action.id, emailConfigured);
        case "invite":
          return reissueAdminInvite(action.id, emailConfigured);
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
      send_email: emailConfigured && sendEmail,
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
      <div className="relative flex flex-1 flex-col bg-canvas">
        <div className="relative flex flex-1 items-center justify-center px-4 py-16">
          <div className="panel w-full max-w-md p-7 text-center">
            <span className="mx-auto inline-flex h-11 w-11 items-center justify-center rounded-full bg-signal-soft text-signal">
              <svg
                width="20"
                height="20"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <rect x="4" y="10" width="16" height="10" rx="2" />
                <path d="M8 10V7a4 4 0 0 1 8 0v3" />
              </svg>
            </span>
            <h1 className="font-display mt-4 text-[28px] font-extrabold text-ink">
              Administrator only
            </h1>
            <p className="mt-2 text-[12px] leading-6 text-muted">
              This area manages billing access and invitations. Your account
              does not have the admin role.
            </p>
            <Link href="/" className="btn btn-primary mt-5">
              Back to dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (view === "revenue") {
    return <AdminRevenueView onBack={() => setView("access")} />;
  }

  return (
    <div className="relative flex flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[440px] overflow-hidden">
        <div className="court-lines" />
      </div>

      <main className="relative mx-auto w-full max-w-[1360px] px-4 pb-20 pt-5 sm:px-8 sm:pt-6">
        <SectionHeader
          eyebrow="Admin workspace"
          title="Users and access"
          description="Create accounts, set a plan and an access window, then send the single-use activation link. Sessions are revoked server-side when access is suspended or reset."
          action={
            <div className="flex flex-wrap items-center gap-3 text-[12px] text-muted">
              <span>{users.length} listed</span>
              <span aria-hidden="true">·</span>
              <span>{plans.length} plans</span>
              <button
                type="button"
                onClick={() => setView("revenue")}
                className="btn min-h-9"
              >
                Revenue
              </button>
            </div>
          }
        />

        {twoFactorGate && (
          <section className="mt-5 rounded-lg border border-gold/30 bg-gold-soft p-4">
            <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-gold">
              Two-factor required
            </p>
            <p className="mt-1 text-[11.5px] leading-5 text-ink">
              Administrator access stays locked until you enable an
              authenticator app. Open your account settings, set up two-factor,
              then return here.
            </p>
            <Link href="/account" className="btn mt-3">
              Open account settings
            </Link>
          </section>
        )}

        {actionError && (
          <div
            role="alert"
            className="mt-5 rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11.5px] leading-5 text-signal"
          >
            {actionError}
          </div>
        )}

        {invite && (
          <section
            role="status"
            className="mt-5 rounded-lg border border-signal/25 bg-signal-soft p-4"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-signal">
                  Single-use activation link
                </p>
                <p className="mt-1 text-[11.5px] font-medium text-ink">
                  {invite.emailSent
                    ? `Emailed to ${invite.email}. It expires `
                    : invite.emailQueued
                      ? `Email queued for ${invite.email}. It expires `
                      : `Send this to ${invite.email}. It expires `}
                  {formatDateTime(invite.expiresAt)} and can only be used
                  once.
                </p>
                {!invite.emailSent &&
                  !invite.emailQueued &&
                  invite.emailError && (
                    <p className="mt-1 text-[11px] leading-4 text-signal">
                      Email not sent: {invite.emailError}
                    </p>
                  )}
                <p className="mt-2 break-all rounded-md border border-line bg-surface px-2.5 py-2 font-mono text-[11px] leading-5 text-ink">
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
                  className="btn btn-ghost"
                >
                  Dismiss
                </button>
              </div>
            </div>
          </section>
        )}

        <AdminHealthPanel />

        <div className="mt-6 grid gap-5 xl:grid-cols-[360px_minmax(0,1fr)] xl:items-start">
          <div className="flex flex-col gap-5">
            <section className="panel p-5">
              <p className="eyebrow">Invite</p>
              <h2 className="font-display mt-2 text-[22px] font-extrabold leading-none tracking-[-0.01em] text-ink">
                Create account
              </h2>
              <p className="mt-2 text-[12px] leading-5 text-muted">
                The account starts pending. The customer activates it with
                the link returned here.
              </p>

              <form
                onSubmit={submitCreate}
                className="mt-4 flex flex-col gap-3"
              >
                <label className="flex flex-col gap-1">
                  <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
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
                  <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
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
                    <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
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
                    <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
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
                  <span className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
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
                {emailConfigured && (
                  <label className="flex items-start gap-2 rounded-lg border border-line bg-surface-muted/25 p-2.5">
                    <input
                      type="checkbox"
                      checked={sendEmail}
                      onChange={(event) => setSendEmail(event.target.checked)}
                      className="mt-0.5 h-3.5 w-3.5 shrink-0"
                    />
                    <span className="text-[11px] leading-4 text-muted">
                      Email the activation link. It stays available here to
                      copy as a fallback.
                    </span>
                  </label>
                )}
                <button
                  type="submit"
                  disabled={createMutation.isPending || plans.length === 0}
                  className="btn btn-primary mt-1 w-full"
                >
                  {createMutation.isPending
                    ? "Creating…"
                    : emailConfigured && sendEmail
                      ? "Create and send invite"
                      : "Create and generate invite"}
                </button>
              </form>
            </section>

            <section className="panel overflow-hidden">
              <div className="border-b border-line px-4 py-3">
                <h2 className="font-display text-[17px] font-extrabold tracking-[-0.01em] text-ink">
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
                            <span className="shrink-0 text-[11px] text-muted">
                              {formatDateTime(event.created_at)}
                            </span>
                          </div>
                          <p className="mt-0.5 truncate text-[11px] text-muted">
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
                  <div>
                    <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
                      Directory
                    </p>
                    <h2 className="font-display mt-0.5 text-[22px] font-extrabold tracking-[-0.01em] text-ink">
                      Accounts
                    </h2>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="search"
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                      placeholder="Search email or name…"
                      aria-label="Search accounts"
                      className="control w-full sm:w-56"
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
                  <div className="hidden overflow-x-auto lg:block">
                    <table className="w-full min-w-[900px] border-collapse text-left">
                      <thead>
                        <tr className="border-b border-line bg-surface-muted/35 text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
                          <th className="px-4 py-2.5">Account</th>
                          <th className="px-3 py-2.5">Plan</th>
                          <th className="px-3 py-2.5">Access</th>
                          <th className="px-3 py-2.5">Sessions</th>
                          <th className="px-3 py-2.5">Actions</th>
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
                                  <button
                                    type="button"
                                    onClick={() => setSelectedUserId(account.id)}
                                    className="text-left text-[11.5px] font-semibold text-ink underline-offset-2 hover:text-court hover:underline"
                                  >
                                    {account.name || account.email}
                                  </button>
                                  <StatusPill status={account.status} />
                                  {account.role === "admin" && (
                                    <span className="rounded-full border border-line px-1.5 py-0.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                                      Admin
                                    </span>
                                  )}
                                </div>
                                <span className="text-[11px] text-muted">
                                  {account.email}
                                </span>
                                <span className="text-[11px] text-muted">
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
                                className="control select-control min-h-9 w-full max-w-[118px] text-base sm:text-[12px]"
                              >
                                {plans.map((plan) => (
                                  <option key={plan.key} value={plan.key}>
                                    {plan.name}
                                  </option>
                                ))}
                              </select>
                              <p className="mt-1 text-[11px] text-muted">
                                {formatMoney(
                                  account.plan.price_cents,
                                  account.plan.currency
                                )}
                              </p>
                            </td>
                            <td className="px-3 py-3">
                              <p className="text-[12px] font-medium tabular-nums text-ink">
                                {account.days_remaining == null
                                  ? "No expiry"
                                  : `${account.days_remaining} days left`}
                              </p>
                              <p className="text-[11px] text-muted">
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
                                className="mt-1 text-[11px] font-medium text-link disabled:opacity-50"
                              >
                                Extend +30 days
                              </button>
                            </td>
                            <td className="px-3 py-3">
                              <p className="text-[12px] font-medium tabular-nums text-ink">
                                {account.active_sessions}
                              </p>
                              <p className="text-[11px] text-muted">
                                Last login {formatDate(account.last_login_at)}
                              </p>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setConfirmAction({
                                      kind: "revoke",
                                      id: account.id,
                                      email: account.email,
                                    })
                                  }
                                  disabled={actionMutation.isPending}
                                  className="mt-1 text-[11px] font-medium text-muted underline-offset-3 hover:text-ink hover:underline disabled:opacity-50"
                                >
                                  Revoke sessions
                                </button>
                            </td>
                            <td className="px-3 py-3">
                              <div className="flex flex-wrap gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => setSelectedUserId(account.id)}
                                  className="btn min-h-9 px-2 text-[11px]"
                                >
                                  Details
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    actionMutation.mutate({
                                      kind: "invite",
                                      id: account.id,
                                    })
                                  }
                                  disabled={actionMutation.isPending}
                                  className="btn min-h-9 px-2 text-[11px]"
                                >
                                  New invite
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setConfirmAction({
                                      kind: "reset",
                                      id: account.id,
                                      email: account.email,
                                    })
                                  }
                                  disabled={actionMutation.isPending}
                                  className="btn min-h-9 px-2 text-[11px]"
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
                                    className="btn min-h-9 px-2 text-[11px]"
                                  >
                                    Reactivate
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      setConfirmAction({
                                        kind: "suspend",
                                        id: account.id,
                                        email: account.email,
                                      })
                                    }
                                    disabled={
                                      actionMutation.isPending ||
                                      account.id === user?.id
                                    }
                                    title={
                                      account.id === user?.id
                                        ? "You cannot suspend your own account"
                                        : undefined
                                    }
                                    className="btn min-h-7 border-signal/25 px-2 text-[11px] text-signal hover:bg-signal-soft disabled:opacity-35"
                                  >
                                    Suspend
                                  </button>
                                )}
                              </div>
                              {account.notes && (
                                <p className="mt-1.5 max-w-[240px] whitespace-pre-wrap text-[11px] leading-4 text-muted">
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

                {!usersQuery.isLoading &&
                  !usersQuery.isError &&
                  users.length > 0 && (
                    <ul className="divide-y divide-line lg:hidden">
                      {users.map((account) => (
                        <li key={account.id} className="p-4">
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <p className="truncate text-[13px] font-semibold text-ink">
                                  {account.name || account.email}
                                </p>
                                <StatusPill status={account.status} />
                              </div>
                              <p className="mt-0.5 truncate text-[11px] text-muted">
                                {account.email}
                              </p>
                              <p className="mt-1 text-[12px] text-muted">
                                {account.plan.name} ·{" "}
                                {account.days_remaining == null
                                  ? "No expiry"
                                  : `${account.days_remaining} days left`}{" "}
                                · {account.active_sessions} session
                                {account.active_sessions === 1 ? "" : "s"}
                              </p>
                            </div>
                            <button
                              type="button"
                              onClick={() => setSelectedUserId(account.id)}
                              className="btn btn-primary min-h-11 shrink-0 px-3 text-[11px]"
                            >
                              Manage
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
              </section>
            </div>

            <section className="mt-5 grid gap-4 md:grid-cols-3">
              {plans.map((plan) => (
                <div key={plan.key} className="panel p-4">
                  <div className="flex items-baseline justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <h3 className="font-display text-[20px] font-extrabold text-ink">
                        {plan.name}
                      </h3>
                    </div>
                    <span className="stat-value text-[17px] text-ink">
                      {formatMoney(plan.price_cents, plan.currency)}
                    </span>
                  </div>
                  <p className="mt-2 text-[12px] leading-5 text-muted">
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
                  <p className="mt-1 text-[11px] text-muted">
                    {plan.features.max_sessions} concurrent session
                    {plan.features.max_sessions === 1 ? "" : "s"}
                  </p>
                </div>
              ))}
            </section>

        <ConfirmDialog
          open={confirmAction !== null}
          title={
            confirmAction?.kind === "suspend"
              ? `Suspend ${confirmAction.email}?`
              : confirmAction?.kind === "reset"
                ? `Reset the password for ${confirmAction.email}?`
                : `Revoke every session for ${confirmAction?.email}?`
          }
          description={
            confirmAction?.kind === "suspend"
              ? "Sign-in is blocked and every active session is revoked. You can reactivate the account later."
              : confirmAction?.kind === "reset"
                ? "All sessions are signed out and a fresh activation link is issued."
                : "The account stays active, but every device is signed out."
          }
          inputLabel={
            confirmAction?.kind === "suspend" ? "Reason (optional)" : undefined
          }
          inputPlaceholder="Payment issue, customer request..."
          confirmLabel={
            confirmAction?.kind === "suspend"
              ? "Suspend account"
              : confirmAction?.kind === "reset"
                ? "Reset password"
                : "Revoke sessions"
          }
          tone={confirmAction?.kind === "suspend" ? "danger" : "primary"}
          pending={actionMutation.isPending}
          onCancel={() => setConfirmAction(null)}
          onConfirm={(value) => {
            if (!confirmAction) return;
            const { kind, id } = confirmAction;
            actionMutation.mutate(
              kind === "suspend"
                ? { kind: "suspend", id, reason: value }
                : kind === "reset"
                  ? { kind: "reset", id }
                  : { kind: "revoke", id },
              { onSettled: () => setConfirmAction(null) }
            );
          }}
        />

        <AdminUserDrawer
          userId={selectedUserId}
          plans={plans}
          currentUserId={user?.id}
          emailConfigured={emailConfigured}
          onClose={() => setSelectedUserId(null)}
          onChanged={refreshAdmin}
        />
      </main>
    </div>
  );
}
