"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";

import { ApiError, resetPassword } from "@/lib/api";
import { AuthCardShell } from "./AuthCardShell";

export function ResetPasswordView() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const matches = password === "" || password === confirm;

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (password.length < 10) {
      setError("Use at least 10 characters for your password.");
      return;
    }
    if (password !== confirm) {
      setError("The passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      await resetPassword(token, password);
      setDone(true);
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not reset the password. Request a new link."
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (!token) {
    return (
      <AuthCardShell>
        <p className="eyebrow">Reset link</p>
        <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
          This link is incomplete.
        </h1>
        <p className="mt-3 text-[12px] leading-5 text-muted">
          Password reset links are single-use and expire after four hours.
          Request a fresh one and open it from your inbox.
        </p>
        <Link
          href="/forgot-password"
          className="btn btn-primary mt-5 min-h-11 w-full"
        >
          Request a new link
        </Link>
        <p className="mt-4 text-center text-[10.5px] text-muted">
          <Link href="/login" className="text-link">
            Back to sign in
          </Link>
        </p>
      </AuthCardShell>
    );
  }

  if (done) {
    return (
      <AuthCardShell>
        <p className="eyebrow">Password updated</p>
        <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
          You can sign in now.
        </h1>
        <p className="mt-3 text-[12px] leading-5 text-muted">
          Your new password is active. Every other session has been signed out.
        </p>
        <Link href="/login" className="btn btn-primary mt-5 min-h-11 w-full">
          Sign in
        </Link>
      </AuthCardShell>
    );
  }

  return (
    <AuthCardShell>
      <p className="eyebrow">Set a new password</p>
      <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
        Choose a new password.
      </h1>
      <p className="mt-3 text-[12px] leading-5 text-muted">
        Use at least 10 characters. All other sessions will be signed out.
      </p>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11.5px] leading-5 text-signal"
        >
          {error}
        </div>
      )}

      <form onSubmit={submit} className="mt-5 flex flex-col gap-3.5">
        <label className="flex flex-col gap-1.5">
          <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
            New password
          </span>
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="new-password"
            required
            minLength={10}
            maxLength={200}
            autoFocus
            className="control w-full"
            placeholder="At least 10 characters"
          />
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
            Confirm new password
          </span>
          <input
            type="password"
            value={confirm}
            onChange={(event) => setConfirm(event.target.value)}
            autoComplete="new-password"
            required
            minLength={10}
            maxLength={200}
            className="control w-full"
            placeholder="Repeat it"
          />
        </label>
        {!matches && (
          <p className="text-[10.5px] text-signal">
            The passwords do not match yet.
          </p>
        )}

        <button
          type="submit"
          disabled={submitting || !matches || password.length < 10}
          className="btn btn-primary min-h-11 w-full"
        >
          {submitting ? "Updating…" : "Update password"}
        </button>
      </form>
    </AuthCardShell>
  );
}
