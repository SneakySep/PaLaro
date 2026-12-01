"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

import { ApiError, deleteAccount, downloadAccountExport } from "@/lib/api";
import { useAuth } from "./AuthProvider";

export function AccountDataPanel() {
  const router = useRouter();
  const { setUser } = useAuth();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [reason, setReason] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [showDelete, setShowDelete] = useState(false);

  const exportData = async () => {
    setExportError(null);
    setExporting(true);
    try {
      await downloadAccountExport();
    } catch (cause) {
      setExportError(
        cause instanceof ApiError
          ? cause.message
          : "Could not prepare your export. Try again."
      );
    } finally {
      setExporting(false);
    }
  };

  const submitDelete = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setDeleteError(null);
    setDeleting(true);
    try {
      await deleteAccount(password, confirmation, reason.trim());
      setUser(null);
      router.replace("/");
    } catch (cause) {
      setDeleteError(
        cause instanceof ApiError
          ? cause.message
          : "Could not close the account. Try again."
      );
    } finally {
      setDeleting(false);
    }
  };

  return (
    <section className="panel p-5">
      <h2 className="font-display text-[19px] font-extrabold tracking-[-0.01em] text-ink">
        Your data and account
      </h2>
      <p className="mt-1 text-[10.5px] leading-5 text-muted">
        Download a portable copy of your account data, or close your account.
      </p>

      <div className="mt-3 rounded-lg border border-line bg-surface-muted/25 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-[11.5px] font-semibold text-ink">Data export</p>
            <p className="mt-0.5 text-[9.5px] leading-4 text-muted">
              JSON copy of your profile, sessions, and billing records.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void exportData()}
            disabled={exporting}
            className="btn min-h-9 text-[10.5px]"
          >
            {exporting ? "Preparing…" : "Download JSON"}
          </button>
        </div>
        {exportError && (
          <p role="alert" className="mt-2 text-[10px] text-signal">
            {exportError}
          </p>
        )}
      </div>

      <div className="mt-3 rounded-lg border border-signal/25 bg-signal-soft/40 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-[11.5px] font-semibold text-ink">
              Close account
            </p>
            <p className="mt-0.5 text-[9.5px] leading-4 text-muted">
              Access ends immediately. Billing records may be retained where
              required by law.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowDelete((value) => !value)}
            className="btn min-h-9 border-signal/25 text-[10.5px] text-signal"
            aria-expanded={showDelete}
          >
            {showDelete ? "Hide" : "Close account"}
          </button>
        </div>

        {showDelete && (
          <form onSubmit={submitDelete} className="mt-3 flex flex-col gap-2.5">
            <p className="text-[10px] leading-4 text-signal">
              This cannot be undone from the app. Type DELETE and confirm your
              password.
            </p>
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
              placeholder="Current password"
              aria-label="Current password"
              className="control w-full"
            />
            <input
              type="text"
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
              required
              placeholder="Type DELETE"
              aria-label="Type DELETE to confirm"
              className="control w-full"
            />
            <textarea
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              rows={2}
              maxLength={500}
              placeholder="Reason (optional)"
              aria-label="Reason for closing the account"
              className="control w-full py-2"
            />
            {deleteError && (
              <p role="alert" className="text-[10px] text-signal">
                {deleteError}
              </p>
            )}
            <button
              type="submit"
              disabled={
                deleting ||
                confirmation.trim().toUpperCase() !== "DELETE" ||
                password.length === 0
              }
              className="btn min-h-9 border-signal/30 text-[10.5px] text-signal"
            >
              {deleting ? "Closing…" : "Permanently close my account"}
            </button>
          </form>
        )}
      </div>
    </section>
  );
}
