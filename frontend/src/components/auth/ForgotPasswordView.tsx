"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { ApiError, forgotPassword, getPublicConfig } from "@/lib/api";
import { AuthCardShell } from "./AuthCardShell";
import { Turnstile } from "./Turnstile";

export function ForgotPasswordView() {
  const [email, setEmail] = useState("");
  const [captcha, setCaptcha] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const configQuery = useQuery({
    queryKey: ["public", "config"],
    queryFn: getPublicConfig,
    staleTime: 10 * 60_000,
  });

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await forgotPassword(email.trim(), captcha ?? undefined);
      setSent(true);
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not send the reset email. Try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthCardShell>
      {sent ? (
        <div>
          <p className="eyebrow">Check your inbox</p>
          <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
            Reset link sent.
          </h1>
          <p className="mt-3 text-[12px] leading-5 text-muted">
            If an account exists for{" "}
            <strong className="text-ink">{email.trim()}</strong>, a password
            reset link is on its way. It expires in four hours.
          </p>
          <p className="mt-3 text-[10.5px] leading-5 text-muted">
            Did not get it? Check spam, then{" "}
            <button
              type="button"
              onClick={() => setSent(false)}
              className="text-link"
            >
              try again
            </button>
            .
          </p>
          <Link href="/login" className="btn btn-primary mt-5 min-h-11 w-full">
            Back to sign in
          </Link>
        </div>
      ) : (
        <div>
          <p className="eyebrow">Password reset</p>
          <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
            Forgot your password?
          </h1>
          <p className="mt-3 text-[12px] leading-5 text-muted">
            Enter the email on your account and we will send a link to set a
            new one.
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
                Email
              </span>
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                autoComplete="email"
                required
                autoFocus
                className="control w-full"
                placeholder="you@example.com"
              />
            </label>

            <Turnstile
              siteKey={configQuery.data?.turnstile_site_key}
              onToken={setCaptcha}
              action="forgot-password"
            />

            <button
              type="submit"
              disabled={submitting}
              className="btn btn-primary min-h-11 w-full"
            >
              {submitting ? "Sending…" : "Send reset link"}
            </button>
          </form>

          <p className="mt-4 text-center text-[10.5px] text-muted">
            Remembered it?{" "}
            <Link href="/login" className="text-link">
              Sign in
            </Link>
          </p>
        </div>
      )}
    </AuthCardShell>
  );
}
