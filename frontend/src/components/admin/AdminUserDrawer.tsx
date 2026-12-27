"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  changeAdminUserPlan,
  extendAdminUser,
  getAdminUser,
  reactivateAdminUser,
  reissueAdminInvite,
  resetAdminPassword,
  revokeAdminUserSessions,
  suspendAdminUser,
  updateAdminUserNotes,
} from "@/lib/api";
import type {
  AdminAccountDetail,
  AuditEvent,
  InviteResponse,
  Plan,
} from "@/lib/types";
import { useDialog } from "@/lib/useDialog";
import { PlanBadge } from "@/components/ui/PlanBadge";
import { StatusPill } from "@/components/ui/StatusPill";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";

interface AdminUserDrawerProps {
  userId: number | null;
  plans: Plan[];
  currentUserId?: number;
  emailConfigured?: boolean;
  onClose: () => void;
  onChanged: () => Promise<void> | void;
}

interface DrawerBodyProps {
  detail: AdminAccountDetail;
  plans: Plan[];
  currentUserId?: number;
  emailConfigured?: boolean;
  onChanged: () => Promise<void> | void;
}

interface InviteLink {
  email: string;
  url: string;
  expiresAt: string;
  emailSent?: boolean;
  emailQueued?: boolean;
  emailError?: string | null;
}

type DrawerAction =
  | { kind: "extend" }
  | { kind: "plan"; planKey: string }
  | { kind: "suspend"; reason: string }
  | { kind: "reactivate" }
  | { kind: "reset" }
  | { kind: "invite" }
  | { kind: "revoke" };

const ACTION_LABELS: Record<string, string> = {
  user_created: "Account created",
  user_extended: "Access extended",
  plan_changed: "Plan changed",
  user_suspended: "Account suspended",
  user_reactivated: "Account reactivated",
  invite_created: "Invitation issued",
  password_reset: "Password reset",
  sessions_revoked: "Sessions revoked",
  user_notes_updated: "Internal notes updated",
};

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

function detailText(event: AuditEvent): string | null {
  const details = event.details ?? {};
  if (event.action === "plan_changed") {
    const from = typeof details.from === "string" ? details.from : "none";
    const to = typeof details.to === "string" ? details.to : "unknown";
    return `${from} → ${to}`;
  }
  if (
    event.action === "user_extended" &&
    typeof details.expires_at === "string"
  ) {
    return `Until ${formatDate(details.expires_at)}`;
  }
  if (event.action === "user_suspended" && typeof details.reason === "string") {
    return details.reason ? `Reason: ${details.reason}` : "No reason recorded";
  }
  if (event.action === "user_created" && typeof details.plan === "string") {
    return `Plan ${details.plan}`;
  }
  if (event.action === "user_notes_updated") {
    return details.has_notes ? "Notes saved" : "Notes cleared";
  }
  return null;
}

function inviteState(invite: {
  used_at: string | null;
  expires_at: string;
}): { label: string; tone: string } {
  if (invite.used_at) {
    return {
      label: `Used ${formatDate(invite.used_at)}`,
      tone: "text-positive",
    };
  }
  if (new Date(invite.expires_at).getTime() <= Date.now()) {
    return {
      label: `Expired ${formatDate(invite.expires_at)}`,
      tone: "text-muted",
    };
  }
  return {
    label: `Expires ${formatDate(invite.expires_at)}`,
    tone: "text-gold",
  };
}

function DrawerRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-4 px-3.5 py-2.5">
      <span className="shrink-0 text-[11px] font-medium uppercase tracking-[0.08em] text-muted">
        {label}
      </span>
      <span className="min-w-0 text-right text-[11.5px] font-medium text-ink">
        {children}
      </span>
    </div>
  );
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="mb-2 text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
      {children}
    </h3>
  );
}

function DrawerHeader({
  detail,
  onClose,
  loading,
}: {
  detail?: AdminAccountDetail;
  onClose: () => void;
  loading: boolean;
}) {
  return (
    <div className="flex items-start justify-between gap-4 px-5 pb-4 pt-4">
      <div className="min-w-0">
        <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
          Account record
        </p>
        <h2
          id="admin-user-title"
          className="mt-1.5 font-display text-[27px] font-extrabold leading-[1.02] tracking-[-0.01em] text-ink"
        >
          {detail
            ? detail.name || detail.email
            : loading
              ? "Loading account…"
              : "Account"}
        </h2>
        {detail && (
          <p className="mt-1 break-all text-[11px] text-muted">{detail.email}</p>
        )}
        {detail && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <StatusPill status={detail.status} />
            <PlanBadge planKey={detail.plan.key} name={detail.plan.name} />
            {detail.role === "admin" && (
              <span className="rounded-full border border-line px-2 py-0.5 text-[11px] font-bold uppercase tracking-[0.1em] text-muted">
                Admin
              </span>
            )}
          </div>
        )}
      </div>
      <button
        type="button"
        onClick={onClose}
        aria-label="Close"
        className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border border-line bg-surface text-muted transition-colors hover:border-line-strong hover:bg-surface-muted hover:text-ink lg:h-9 lg:w-9"
      >
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        >
          <path d="M18 6L6 18M6 6l12 12" />
        </svg>
      </button>
    </div>
  );
}

/** Editable half of the drawer. Keyed by account id so state resets cleanly. */
function DrawerBody({
  detail,
  plans,
  currentUserId,
  emailConfigured,
  onChanged,
}: DrawerBodyProps) {
  const queryClient = useQueryClient();
  const [planKey, setPlanKey] = useState(detail.plan.key);
  const [notes, setNotes] = useState(detail.notes);
  const [notesSaved, setNotesSaved] = useState(false);
  const [invite, setInvite] = useState<InviteLink | null>(null);
  const [copied, setCopied] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<
    "suspend" | "reset" | "revoke" | null
  >(null);

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({
        queryKey: ["admin", "user", detail.id],
      }),
      Promise.resolve(onChanged()),
    ]);
  };

  const actionMutation = useMutation({
    mutationFn: async (action: DrawerAction) => {
      switch (action.kind) {
        case "extend":
          return extendAdminUser(detail.id, 30);
        case "plan":
          return changeAdminUserPlan(detail.id, action.planKey);
        case "suspend":
          return suspendAdminUser(detail.id, action.reason);
        case "reactivate":
          return reactivateAdminUser(detail.id);
        case "reset":
          return resetAdminPassword(detail.id, Boolean(emailConfigured));
        case "invite":
          return reissueAdminInvite(detail.id, Boolean(emailConfigured));
        case "revoke":
          return revokeAdminUserSessions(detail.id);
      }
    },
    onSuccess: async (response) => {
      setActionError(null);
      if (
        response &&
        typeof response === "object" &&
        "invite_token" in response
      ) {
        const inviteResponse = response as InviteResponse;
        setInvite({
          email: inviteResponse.user.email,
          url: `${window.location.origin}/activate?token=${encodeURIComponent(
            inviteResponse.invite_token
          )}`,
          expiresAt: inviteResponse.invite_expires_at,
          emailSent: inviteResponse.email_sent,
          emailQueued: inviteResponse.email_queued,
          emailError: inviteResponse.email_error,
        });
        setCopied(false);
      }
      await refresh();
    },
    onError: (error) => {
      setActionError(
        error instanceof ApiError ? error.message : "That action failed."
      );
    },
  });

  const notesMutation = useMutation({
    mutationFn: () => updateAdminUserNotes(detail.id, notes.trim()),
    onSuccess: async (response) => {
      setNotes(response.notes);
      setNotesSaved(true);
      setActionError(null);
      await refresh();
    },
    onError: (error) => {
      setActionError(
        error instanceof ApiError ? error.message : "Could not save notes."
      );
    },
  });

  const copyInvite = async () => {
    if (!invite) return;
    try {
      await navigator.clipboard.writeText(invite.url);
      setCopied(true);
    } catch {
      setActionError("Could not copy automatically; select the link manually.");
    }
  };

  const suspend = () => setConfirm("suspend");

  const resetPassword = () => setConfirm("reset");

  const revokeSessions = () => setConfirm("revoke");

  const busy = actionMutation.isPending;

  return (
    <div className="flex flex-col gap-5 px-5 pb-8">
      {actionError && (
        <div
          role="alert"
          className="rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11px] leading-5 text-signal"
        >
          {actionError}
        </div>
      )}

      <div className="divide-y divide-line rounded-xl border border-line">
        <DrawerRow label="Plan">
          <span className="inline-flex items-center gap-1.5">
            {detail.plan.name}
            <span className="text-[11px] text-muted">
              {formatMoney(detail.plan.price_cents, detail.plan.currency)}
            </span>
          </span>
        </DrawerRow>
        <DrawerRow label="Access">
          <span className="tabular-nums">
            {formatDate(detail.access_starts_at)} –{" "}
            {formatDate(detail.access_expires_at)}
          </span>
          <span className="mt-0.5 block text-[11px] font-normal text-muted">
            {detail.days_remaining == null
              ? "No expiry"
              : `${detail.days_remaining} days remaining`}
            {detail.stored_status !== detail.status
              ? ` · stored ${detail.stored_status}`
              : ""}
          </span>
        </DrawerRow>
        <DrawerRow label="Last login">
          <span className="tabular-nums">
            {formatDateTime(detail.last_login_at)}
          </span>
        </DrawerRow>
        <DrawerRow label="Created">
          <span className="tabular-nums">{formatDate(detail.created_at)}</span>
          {detail.created_by && (
            <span className="mt-0.5 block text-[11px] font-normal text-muted">
              by {detail.created_by}
            </span>
          )}
        </DrawerRow>
        <DrawerRow label="Sessions">
          <span className="tabular-nums">{detail.active_sessions} active</span>
        </DrawerRow>
      </div>

      {invite && (
        <div className="rounded-xl border border-signal/25 bg-signal-soft p-3">
          <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-signal">
            Single-use activation link
          </p>
          <p className="mt-1 text-[12px] leading-5 text-ink">
            {invite.emailSent
              ? `Emailed to ${invite.email}. Expires `
              : invite.emailQueued
                ? `Email queued for ${invite.email}. Expires `
                : `Send to ${invite.email}. Expires `}
            {formatDateTime(invite.expiresAt)}.
          </p>
          {!invite.emailSent && !invite.emailQueued && invite.emailError && (
            <p className="mt-1 text-[11px] leading-4 text-signal">
              Email not sent: {invite.emailError}
            </p>
          )}
          <p className="mt-2 break-all rounded-md border border-line bg-surface px-2.5 py-2 font-mono text-[11px] leading-5 text-ink">
            {invite.url}
          </p>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              onClick={copyInvite}
              className="btn min-h-11 px-2 text-[11px] lg:min-h-7"
            >
              {copied ? "Copied" : "Copy link"}
            </button>
            <button
              type="button"
              onClick={() => setInvite(null)}
              className="btn btn-ghost min-h-11 px-2 text-[11px] lg:min-h-7"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      <section>
        <SectionTitle>Quick actions</SectionTitle>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => actionMutation.mutate({ kind: "extend" })}
            disabled={busy}
            className="btn btn-primary min-h-11 px-2.5 text-[11px] lg:min-h-8"
          >
            Extend +30 days
          </button>
          <button
            type="button"
            onClick={() => actionMutation.mutate({ kind: "invite" })}
            disabled={busy}
            className="btn min-h-11 px-2.5 text-[11px] lg:min-h-8"
          >
            New invite
          </button>
          <button
            type="button"
            onClick={resetPassword}
            disabled={busy}
            className="btn min-h-11 px-2.5 text-[11px] lg:min-h-8"
          >
            Reset password
          </button>
          <button
            type="button"
            onClick={revokeSessions}
            disabled={busy}
            className="btn min-h-11 px-2.5 text-[11px] lg:min-h-8"
          >
            Revoke sessions
          </button>
          {detail.status === "suspended" ? (
            <button
              type="button"
              onClick={() => actionMutation.mutate({ kind: "reactivate" })}
              disabled={busy}
              className="btn min-h-11 px-2.5 text-[11px] lg:min-h-8"
            >
              Reactivate
            </button>
          ) : (
            <button
              type="button"
              onClick={suspend}
              disabled={busy || detail.id === currentUserId}
              title={
                detail.id === currentUserId
                  ? "You cannot suspend your own account"
                  : undefined
              }
              className="btn min-h-11 border-signal/25 px-2.5 text-[11px] text-signal hover:bg-signal-soft disabled:opacity-35 lg:min-h-8"
            >
              Suspend
            </button>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-end gap-2 rounded-lg border border-line bg-surface-muted/25 p-2.5">
          <label className="flex min-w-0 flex-1 flex-col gap-1">
            <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
              Change plan
            </span>
            <select
              value={planKey}
              onChange={(event) => setPlanKey(event.target.value)}
              className="control select-control min-h-11 w-full text-base sm:min-h-8 sm:text-[12px]"
            >
              {plans.map((plan) => (
                <option key={plan.key} value={plan.key}>
                  {plan.name}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() =>
              actionMutation.mutate({ kind: "plan", planKey })
            }
            disabled={busy || !planKey || planKey === detail.plan.key}
            className="btn min-h-11 px-2.5 text-[11px] lg:min-h-8"
          >
            Apply plan
          </button>
        </div>
      </section>

      <section>
        <div className="flex items-center justify-between gap-3">
          <SectionTitle>Internal notes</SectionTitle>
          {notesSaved && (
            <span role="status" className="text-[11px] font-semibold text-positive">Saved</span>
          )}
        </div>
        <textarea
          value={notes}
          onChange={(event) => {
            setNotes(event.target.value);
            setNotesSaved(false);
          }}
          rows={3}
          maxLength={4000}
          placeholder="Payment reference, support context, special terms…"
          className="control w-full resize-y py-2 text-base sm:text-[11px]"
          aria-label="Internal notes"
        />
        <div className="mt-1.5 flex items-center justify-between gap-2">
          <span className="text-[11px] text-muted">Visible to admins only.</span>
          <button
            type="button"
            onClick={() => notesMutation.mutate()}
            disabled={notesMutation.isPending || notes.trim() === detail.notes}
            className="btn min-h-11 px-2 text-[11px] lg:min-h-7"
          >
            {notesMutation.isPending ? "Saving…" : "Save notes"}
          </button>
        </div>
      </section>

      <section>
        <SectionTitle>
          Active sessions ({detail.sessions.length})
        </SectionTitle>
        {detail.sessions.length === 0 ? (
          <p className="rounded-lg border border-line bg-surface-muted/25 px-3 py-3 text-[12px] text-muted">
            No active sessions.
          </p>
        ) : (
          <ul className="divide-y divide-line rounded-lg border border-line">
            {detail.sessions.map((session) => (
              <li
                key={session.id}
                className="flex items-start justify-between gap-3 px-3 py-2.5"
              >
                <div className="min-w-0">
                  <p className="truncate text-[12px] font-medium text-ink">
                    {session.user_agent || "Unknown device"}
                  </p>
                  <p className="mt-0.5 text-[11px] text-muted">
                    {session.ip || "No IP"} · last seen{" "}
                    {formatDateTime(session.last_seen_at)}
                  </p>
                </div>
                <span className="shrink-0 text-[11px] tabular-nums text-muted">
                  {formatDate(session.created_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <SectionTitle>Account timeline</SectionTitle>
        {detail.events.length === 0 ? (
          <p className="rounded-lg border border-line bg-surface-muted/25 px-3 py-3 text-[12px] text-muted">
            No recorded actions yet.
          </p>
        ) : (
          <ol className="ml-1 border-l border-line">
            {detail.events.map((event) => {
              const extra = detailText(event);
              return (
                <li key={event.id} className="relative pb-3 pl-4 last:pb-0">
                  <span
                    className="absolute -left-[3.5px] top-1 h-1.5 w-1.5 rounded-full bg-court"
                    aria-hidden="true"
                  />
                  <div className="flex items-baseline justify-between gap-3">
                    <p className="text-[12px] font-semibold text-ink">
                      {ACTION_LABELS[event.action] ??
                        event.action.replaceAll("_", " ")}
                    </p>
                    <span className="shrink-0 text-[11px] tabular-nums text-muted">
                      {formatDateTime(event.created_at)}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-muted">
                    {event.actor ?? "system"}
                    {extra ? ` · ${extra}` : ""}
                  </p>
                </li>
              );
            })}
          </ol>
        )}
      </section>

      {detail.entitlements.length > 0 && (
        <section>
          <SectionTitle>Entitlement history</SectionTitle>
          <ul className="divide-y divide-line rounded-lg border border-line">
            {detail.entitlements.map((entry) => (
              <li
                key={entry.id}
                className="flex items-start justify-between gap-3 px-3 py-2.5"
              >
                <div className="min-w-0">
                  <p className="text-[12px] font-medium text-ink">
                    {entry.plan_name}
                    <span className="ml-1.5 text-[11px] font-normal text-muted">
                      {entry.source}
                    </span>
                  </p>
                  <p className="mt-0.5 text-[11px] text-muted">
                    {formatDate(entry.starts_at)} – {formatDate(entry.ends_at)}
                    {entry.notes ? ` · ${entry.notes}` : ""}
                  </p>
                </div>
                <span className="shrink-0 text-[11px] tabular-nums text-muted">
                  {formatDate(entry.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {detail.invites.length > 0 && (
        <section>
          <SectionTitle>Invitations</SectionTitle>
          <ul className="divide-y divide-line rounded-lg border border-line">
            {detail.invites.map((entry) => {
              const state = inviteState(entry);
              return (
                <li
                  key={entry.id}
                  className="flex items-center justify-between gap-3 px-3 py-2.5"
                >
                  <div>
                    <p className="text-[12px] font-medium capitalize text-ink">
                      {entry.purpose.replaceAll("_", " ")}
                    </p>
                    <p className="mt-0.5 text-[11px] text-muted">
                      Issued {formatDateTime(entry.created_at)}
                    </p>
                  </div>
                  <span
                    className={`shrink-0 text-[11px] font-medium ${state.tone}`}
                  >
                    {state.label}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      <ConfirmDialog
        open={confirm !== null}
        title={
          confirm === "suspend"
            ? `Suspend ${detail.email}?`
            : confirm === "reset"
              ? `Reset the password for ${detail.email}?`
              : `Revoke every session for ${detail.email}?`
        }
        description={
          confirm === "suspend"
            ? "Sign-in is blocked and every active session is revoked. You can reactivate the account later."
            : confirm === "reset"
              ? "All sessions are signed out and a fresh activation link is issued."
              : "The account stays active, but every device is signed out."
        }
        inputLabel={confirm === "suspend" ? "Reason (optional)" : undefined}
        inputPlaceholder="Payment issue, customer request..."
        confirmLabel={
          confirm === "suspend"
            ? "Suspend account"
            : confirm === "reset"
              ? "Reset password"
              : "Revoke sessions"
        }
        tone={confirm === "suspend" ? "danger" : "primary"}
        pending={busy}
        onCancel={() => setConfirm(null)}
        onConfirm={(value) => {
          if (!confirm) return;
          const kind = confirm;
          actionMutation.mutate(
            kind === "suspend" ? { kind: "suspend", reason: value } : { kind },
            { onSettled: () => setConfirm(null) }
          );
        }}
      />
    </div>
  );
}

/** Slide-over account record with access controls, sessions, and history. */
export function AdminUserDrawer({
  userId,
  plans,
  currentUserId,
  emailConfigured,
  onClose,
  onChanged,
}: AdminUserDrawerProps) {
  const dialogRef = useDialog<HTMLElement>(userId !== null, onClose);
  const detailQuery = useQuery({
    queryKey: ["admin", "user", userId],
    queryFn: () => getAdminUser(userId as number),
    enabled: userId !== null,
  });
  const detail = detailQuery.data;

  return (
    <AnimatePresence>
      {userId !== null && (
        <>
          <motion.div
            data-dialog-backdrop
            className="fixed inset-0 z-40 cursor-pointer bg-black/35 backdrop-blur-[3px]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            aria-hidden="true"
          />
          <motion.aside
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="admin-user-title"
            tabIndex={-1}
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-lg flex-col overflow-y-auto border-l border-line bg-surface shadow-[-24px_0_70px_-40px_rgb(0_0_0/0.55)] outline-none sm:rounded-l-xl"
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", damping: 32, stiffness: 340 }}
          >
            <div className="h-1 w-full shrink-0 bg-league" aria-hidden="true" />
            <DrawerHeader
              detail={detail}
              onClose={onClose}
              loading={detailQuery.isLoading}
            />

            {detailQuery.isLoading ? (
              <div className="flex flex-col gap-3 px-5 pb-8">
                <div className="skeleton h-32 w-full rounded-xl" />
                <div className="skeleton h-24 w-full rounded-xl" />
                <div className="skeleton h-40 w-full rounded-xl" />
              </div>
            ) : detailQuery.isError || !detail ? (
              <div className="px-5 pb-8">
                <div className="rounded-xl border border-line bg-surface-muted/30 px-4 py-5">
                  <p className="text-[12px] text-muted">
                    Could not load this account record.
                  </p>
                  <button
                    type="button"
                    onClick={() => void detailQuery.refetch()}
                    className="btn mt-3 min-h-11 px-2.5 text-[11px] lg:min-h-8"
                  >
                    Try again
                  </button>
                </div>
              </div>
            ) : (
              <DrawerBody
                key={detail.id}
                detail={detail}
                plans={plans}
                currentUserId={currentUserId}
                emailConfigured={emailConfigured}
                onChanged={onChanged}
              />
            )}
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
