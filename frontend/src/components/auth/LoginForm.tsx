"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ApiError } from "@/lib/api";
import { APP_HOME, isPublicPath } from "@/lib/public-routes";
import { TwoFactorChallenge, useAuth } from "./AuthProvider";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";

function safeNext(value: string | null): string {
  if (!value) return APP_HOME;
  if (!value.startsWith("/") || value.startsWith("//")) return APP_HOME;
  if (value === "/" || isPublicPath(value.split("?")[0])) return APP_HOME;
  return value;
}

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user, issue, login, verifyTwoFactor } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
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
      if (cause instanceof TwoFactorChallenge) {
        setChallenge(cause.challengeToken);
        setCode("");
        return;
      }
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not sign in. Try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const verify = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!challenge) return;
    setError(null);
    setSubmitting(true);
    try {
      await verifyTwoFactor(challenge, code.trim());
      router.replace(next);
      router.refresh();
    } catch (cause) {
      setError(
        cause instanceof ApiError ? cause.message : "Could not verify the code."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="grid min-h-svh flex-1 bg-surface lg:grid-cols-[minmax(0,1.08fr)_minmax(420px,0.92fr)]">
      {/* Broadcast panel */}
      <section className="relative hidden flex-col overflow-hidden bg-league px-6 py-8 text-league-ink sm:px-10 sm:py-10 lg:flex lg:px-14">
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.22]"
          aria-hidden="true"
          style={{
            backgroundImage:
              "linear-gradient(to right, rgba(255,255,255,0.16) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.16) 1px, transparent 1px)",
            backgroundSize: "72px 72px",
            maskImage: "radial-gradient(circle at 30% 40%, black, transparent 75%)",
            WebkitMaskImage:
              "radial-gradient(circle at 30% 40%, black, transparent 75%)",
          }}
        />
        <div
          className="pointer-events-none absolute -bottom-40 -left-24 h-[520px] w-[520px] rounded-full border border-white/10"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -bottom-24 left-8 h-[360px] w-[360px] rounded-full border border-white/10"
          aria-hidden="true"
        />

        <div className="relative">
          <Logo href="/login" tone="light" showTagline />
        </div>

        <div className="relative my-auto max-w-xl py-12 lg:py-16">
          <p className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-[9.5px] font-bold uppercase tracking-[0.18em] text-league-muted">
            <span className="h-1.5 w-1.5 rounded-full bg-signal" aria-hidden="true" />
            NBA analytics · Philippines
          </p>
          <h1 className="font-display mt-5 text-[46px] font-black leading-[0.92] tracking-[-0.02em] text-white sm:text-[64px] xl:text-[76px]">
            The slate,
            <br />
            before it tips.
          </h1>
          <p className="mt-5 max-w-md text-[13px] leading-6 text-league-muted">
            Game predictions, player projections, and correlated parlay pricing
            in one broadcast-style workspace. Pick a plan, get 30 days of
            access, and cancel whenever you want.
          </p>

          <div className="mt-8 grid max-w-md grid-cols-3 gap-px overflow-hidden rounded-lg border border-white/10 bg-white/10">
            {[
              ["Model", "XGBoost"],
              ["Markets", "Props + ML"],
              ["Access", "30 days"],
            ].map(([label, value]) => (
              <div key={label} className="bg-league px-3 py-3">
                <p className="text-[8.5px] font-bold uppercase tracking-[0.14em] text-league-muted">
                  {label}
                </p>
                <p className="font-display mt-1 text-[13px] font-bold leading-tight text-white">
                  {value}
                </p>
              </div>
            ))}
          </div>
        </div>

        <p className="relative text-[9.5px] font-semibold uppercase tracking-[0.16em] text-league-muted">
          2026 season · PaLaro
        </p>
      </section>

      {/* Sign-in panel */}
      <section className="relative flex flex-col justify-center bg-surface px-5 py-10 sm:px-10 lg:px-12">
        <div className="absolute right-4 top-4">
          <ThemeToggle />
        </div>

        <div className="mx-auto w-full max-w-[380px]">
          <div className="mb-8 lg:hidden">
            <Logo href="/login" showTagline />
          </div>
          <p className="eyebrow">
            {challenge ? "Two-factor check" : "Account"}
          </p>
          <h2 className="font-display mt-2 text-[34px] font-extrabold leading-none tracking-[-0.02em] text-ink">
            {challenge ? "Enter your code" : "Welcome back"}
          </h2>
          <p className="mt-2.5 text-[12px] leading-5 text-muted">
            {challenge
              ? "Open your authenticator app and enter the six-digit code for PaLaro."
              : "Sign in to your PaLaro account to see tonight's slate."}
          </p>

          {(error || (issue && issue.status !== 401)) && (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11.5px] leading-5 text-signal"
            >
              {error ?? issue?.message}
            </div>
          )}

          <form
            onSubmit={challenge ? verify : submit}
            className="mt-6 flex flex-col gap-4"
          >
            {challenge ? (
              <label className="flex flex-col gap-1.5">
                <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
                  Authentication code
                </span>
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={code}
                  onChange={(event) =>
                    setCode(event.target.value.replace(/\D/g, ""))
                  }
                  required
                  autoFocus
                  placeholder="123456"
                  className="control w-full text-center font-mono text-[18px] tracking-[0.4em] tabular-nums"
                />
              </label>
            ) : (
              <>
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
                    placeholder="you@example.com"
                    className="control w-full"
                  />
                </label>

                <label className="flex flex-col gap-1.5">
                  <span className="flex items-center justify-between gap-2">
                    <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
                      Password
                    </span>
                    <Link
                      href="/forgot-password"
                      className="text-[10px] font-medium text-link"
                    >
                      Forgot password?
                    </Link>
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
              </>
            )}

            <button
              type="submit"
              disabled={submitting || (Boolean(challenge) && code.length !== 6)}
              className="btn btn-primary mt-1 min-h-11 w-full text-[12px] font-bold uppercase tracking-[0.08em]"
            >
              {submitting
                ? challenge
                  ? "Verifying…"
                  : "Signing in…"
                : challenge
                  ? "Verify and sign in"
                  : "Sign in"}
            </button>
          </form>

          {challenge ? (
            <button
              type="button"
              onClick={() => {
                setChallenge(null);
                setCode("");
                setError(null);
              }}
              className="mt-4 text-[11px] font-medium text-link"
            >
              Use a different account
            </button>
          ) : (
            <>
              <div className="mt-6 rounded-lg border border-line bg-surface-muted/40 p-3.5">
                <p className="text-[11px] leading-5 text-muted">
                  New to PaLaro?{" "}
                  <Link href="/signup" className="text-link">
                    Create an account
                  </Link>{" "}
                  and pick a plan.
                </p>
                <p className="mt-1 text-[10px] leading-4 text-muted">
                  Have an invitation from the team?{" "}
                  <Link href="/activate" className="text-link">
                    Activate it here
                  </Link>
                  .
                </p>
              </div>

              <div className="mt-4 flex items-center justify-center gap-2 text-[10px] text-muted">
                <Link href="/pricing" className="hover:text-ink">
                  Plans and pricing
                </Link>
                <span aria-hidden="true">·</span>
                <Link href="/legal/terms" className="hover:text-ink">
                  Terms
                </Link>
                <span aria-hidden="true">·</span>
                <Link href="/legal/privacy" className="hover:text-ink">
                  Privacy
                </Link>
              </div>
            </>
          )}

          <p className="mt-6 text-center text-[9.5px] font-semibold uppercase tracking-[0.14em] text-muted">
            18+ only · Play responsibly · Season 2026
          </p>
        </div>
      </section>
    </div>
  );
}
