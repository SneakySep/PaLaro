"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ApiError } from "@/lib/api";
import { useAuth } from "./AuthProvider";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";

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
    <div className="relative flex min-h-svh flex-1 flex-col bg-league text-league-ink">
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.2]"
        aria-hidden="true"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(255,255,255,0.16) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.16) 1px, transparent 1px)",
          backgroundSize: "72px 72px",
          maskImage: "radial-gradient(circle at 50% 30%, black, transparent 78%)",
          WebkitMaskImage:
            "radial-gradient(circle at 50% 30%, black, transparent 78%)",
        }}
      />

      <div className="absolute right-4 top-4 z-10">
        <ThemeToggle />
      </div>

      <div className="relative mx-auto flex w-full max-w-[520px] flex-1 flex-col justify-center px-4 py-14">
        <div className="mb-6 flex items-center justify-between gap-4">
          <Logo href="/login" tone="light" showTagline />
          <Link
            href="/login"
            className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-league-muted transition-colors hover:text-white"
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
        </div>

        <div className="rounded-xl bg-surface p-6 text-ink shadow-[0_40px_90px_-40px_rgb(0_0_0/0.8)] sm:p-8">
          <p className="eyebrow">Invitation</p>
          <h1 className="font-display mt-2 text-[34px] font-extrabold leading-none tracking-[-0.02em] text-ink">
            Activate your account
          </h1>
          <p className="mt-3 text-[12.5px] leading-6 text-muted">
            Choose a password for your PaLaro account. This link works once and
            then expires for security.
          </p>

          {!token ? (
            <div className="mt-6 rounded-lg border border-gold/30 bg-gold-soft p-4 text-[12px] leading-5 text-gold">
              This page needs the invitation token from your activation link.
              Ask the administrator to send the link again if yours is missing.
            </div>
          ) : (
            <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
              {error && (
                <div
                  role="alert"
                  className="rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11.5px] leading-5 text-signal"
                >
                  {error}
                </div>
              )}

              <label className="flex flex-col gap-1.5">
                <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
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
                <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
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
                className="btn btn-primary mt-1 min-h-11 w-full text-[12px] font-bold uppercase tracking-[0.08em]"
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

        <p className="mt-5 text-center text-[9.5px] font-semibold uppercase tracking-[0.16em] text-league-muted">
          Invite-only access · Season 2026
        </p>
      </div>
    </div>
  );
}
