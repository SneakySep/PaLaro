"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ApiError } from "@/lib/api";
import { useAuth } from "./AuthProvider";
import { ThemeToggle } from "@/components/ui/ThemeToggle";

const MIN_PASSWORD = 10;

export function ActivateForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const { user, activateAccount } = useAuth();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (user && !token) router.replace("/");
  }, [user, token, router]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (password.length < MIN_PASSWORD) {
      setError(`Use at least ${MIN_PASSWORD} characters.`);
      return;
    }
    if (password !== confirm) {
      setError("The two passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      await activateAccount(token, password);
      router.replace("/");
      router.refresh();
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not activate your account. Try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[540px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <div className="absolute right-4 top-4 z-10">
        <ThemeToggle />
      </div>

      <div className="relative mx-auto flex w-full max-w-[520px] flex-1 flex-col justify-center px-4 py-16">
        <Link
          href="/login"
          className="mb-6 inline-flex w-fit items-center gap-1 text-[11.5px] font-medium text-muted transition-colors hover:text-ink"
        >
          <svg
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M15 18l-6-6 6-6" />
          </svg>
          Back to sign in
        </Link>

        <div className="panel p-6 sm:p-8">
          <p className="text-[10.5px] font-semibold uppercase tracking-[0.16em] text-signal">
            Invitation
          </p>
          <h1 className="mt-2 font-display text-[34px] font-semibold leading-none tracking-[-0.015em] text-ink">
            Activate your account
          </h1>
          <p className="mt-3 text-[12.5px] leading-6 text-muted">
            Choose a password for your PaLaro account. This link works once and
            then expires for security.
          </p>

          {!token ? (
            <div className="mt-6 rounded-[12px] border border-amber-200/80 bg-amber-50/70 p-4 text-[12px] leading-5 text-amber-800 dark:border-amber-500/20 dark:bg-amber-500/5 dark:text-amber-300">
              This page needs the invitation token from your activation link.
              Ask the administrator to send the link again if yours is missing.
            </div>
          ) : (
            <form onSubmit={submit} className="mt-6 flex flex-col gap-3.5">
              {error && (
                <div
                  role="alert"
                  className="rounded-[10px] border border-red-200 bg-red-50 px-3 py-2.5 text-[11.5px] leading-5 text-red-800 dark:border-red-500/25 dark:bg-red-500/10 dark:text-red-300"
                >
                  {error}
                </div>
              )}

              <label className="flex flex-col gap-1.5">
                <span className="text-[11px] font-semibold text-ink">
                  New password
                </span>
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="new-password"
                  minLength={MIN_PASSWORD}
                  required
                  autoFocus
                  placeholder={`At least ${MIN_PASSWORD} characters`}
                  className="control w-full"
                />
              </label>

              <label className="flex flex-col gap-1.5">
                <span className="text-[11px] font-semibold text-ink">
                  Confirm password
                </span>
                <input
                  type="password"
                  value={confirm}
                  onChange={(event) => setConfirm(event.target.value)}
                  autoComplete="new-password"
                  minLength={MIN_PASSWORD}
                  required
                  placeholder="Repeat your password"
                  className="control w-full"
                />
              </label>

              <button
                type="submit"
                disabled={submitting}
                className="mt-1 inline-flex min-h-10 items-center justify-center rounded-[10px] bg-ink px-4 text-[12px] font-semibold text-canvas transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting ? "Activating…" : "Activate account"}
              </button>
            </form>
          )}

          <p className="mt-5 border-t border-line pt-4 text-[10.5px] leading-4 text-muted">
            Already activated?{" "}
            <Link href="/login" className="text-link">
              Sign in
            </Link>
            .
          </p>
        </div>
      </div>
    </div>
  );
}
