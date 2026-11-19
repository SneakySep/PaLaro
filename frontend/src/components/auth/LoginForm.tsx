"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ApiError } from "@/lib/api";
import { useAuth } from "./AuthProvider";
import { ThemeToggle } from "@/components/ui/ThemeToggle";

function safeNext(value: string | null): string {
  if (!value) return "/";
  if (!value.startsWith("/") || value.startsWith("//")) return "/";
  if (value.startsWith("/login") || value.startsWith("/activate")) return "/";
  return value;
}

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, issue, login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const next = safeNext(searchParams.get("next"));

  useEffect(() => {
    if (user) router.replace(next);
  }, [user, next, router]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      router.replace(next);
      router.refresh();
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not sign in. Try again."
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

      <div className="relative mx-auto flex w-full max-w-[1100px] flex-1 flex-col justify-center px-4 py-14 sm:px-8">
        <div className="grid items-center gap-10 lg:grid-cols-[minmax(0,1fr)_420px]">
          <div className="max-w-xl">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-signal">
              Members only
            </p>
            <h1 className="mt-3 font-display text-[54px] font-semibold leading-[0.94] tracking-[-0.02em] text-ink sm:text-[68px]">
              PaLaro
            </h1>
            <p className="mt-4 max-w-md text-[13.5px] leading-7 text-muted">
              NBA game predictions, player projections, and parlay pricing in
              one workspace. Accounts are issued by the PaLaro team, so every
              seat is intentional.
            </p>

            <div className="mt-8 grid max-w-md grid-cols-3 gap-px overflow-hidden rounded-[14px] border border-line bg-line">
              {[
                ["Model", "XGBoost"],
                ["Markets", "Props + ML"],
                ["Access", "Invite only"],
              ].map(([label, value]) => (
                <div key={label} className="bg-surface px-3 py-3">
                  <p className="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-muted">
                    {label}
                  </p>
                  <p className="mt-1 text-[11.5px] font-medium text-ink">
                    {value}
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div className="panel p-6 sm:p-7">
            <h2 className="font-display text-[26px] font-semibold leading-none tracking-[-0.01em] text-ink">
              Sign in
            </h2>
            <p className="mt-2 text-[11.5px] leading-5 text-muted">
              Use the email address your account was created with.
            </p>

            {(error || (issue && issue.status !== 401)) && (
              <div
                role="alert"
                className="mt-4 rounded-[10px] border border-red-200 bg-red-50 px-3 py-2.5 text-[11.5px] leading-5 text-red-800 dark:border-red-500/25 dark:bg-red-500/10 dark:text-red-300"
              >
                {error ?? issue?.message}
              </div>
            )}

            <form onSubmit={submit} className="mt-5 flex flex-col gap-3.5">
              <label className="flex flex-col gap-1.5">
                <span className="text-[11px] font-semibold text-ink">
                  Email
                </span>
                <input
                  type="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  autoComplete="email"
                  required
                  autoFocus
                  placeholder="you@example.com"
                  className="control w-full"
                />
              </label>

              <label className="flex flex-col gap-1.5">
                <span className="text-[11px] font-semibold text-ink">
                  Password
                </span>
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                  placeholder="Your password"
                  className="control w-full"
                />
              </label>

              <button
                type="submit"
                disabled={submitting}
                className="mt-1 inline-flex min-h-10 items-center justify-center rounded-[10px] bg-ink px-4 text-[12px] font-semibold text-canvas transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting ? "Signing in…" : "Sign in"}
              </button>
            </form>

            <div className="mt-5 border-t border-line pt-4">
              <p className="text-[11px] leading-5 text-muted">
                Have an invitation link?{" "}
                <Link href="/activate" className="text-link">
                  Activate your account
                </Link>
                .
              </p>
              <p className="mt-1.5 text-[10.5px] leading-4 text-muted">
                There is no public sign-up. Contact the administrator if you
                need access.
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
