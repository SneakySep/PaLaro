"use client";

import { FormEvent, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { ApiError, getPublicConfig, joinWaitlist, signup } from "@/lib/api";
import { useAuth } from "./AuthProvider";
import { Turnstile } from "./Turnstile";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";

function AuthAside() {
  return (
    <section className="relative hidden flex-col overflow-hidden bg-league px-8 py-9 text-league-ink lg:flex lg:px-12">
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.18]"
        aria-hidden="true"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(255,255,255,0.16) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.16) 1px, transparent 1px)",
          backgroundSize: "72px 72px",
          maskImage: "radial-gradient(circle at 30% 35%, black, transparent 76%)",
          WebkitMaskImage:
            "radial-gradient(circle at 30% 35%, black, transparent 76%)",
        }}
      />
      <div className="relative">
        <Logo href="/" tone="light" showTagline />
      </div>

      <div className="relative my-auto max-w-md py-10">
        <p className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-[9px] font-bold uppercase tracking-[0.18em] text-league-muted">
          <span className="h-1.5 w-1.5 rounded-full bg-signal" aria-hidden="true" />
          Start in minutes
        </p>
        <h1 className="font-display mt-4 text-[44px] font-black leading-[0.9] tracking-[-0.03em] text-white xl:text-[54px]">
          Your account.
          <br />
          Your slate.
        </h1>
        <p className="mt-4 text-[12.5px] leading-6 text-league-muted">
          Create an account, confirm your email, then choose the 30-day plan
          that fits how you work the board.
        </p>

        <ul className="mt-7 space-y-3">
          {[
            "Full game board on every tier",
            "Player props with book-line context",
            "Correlated parlay pricing",
            "Cancel card renewals anytime",
          ].map((item) => (
            <li
              key={item}
              className="flex items-start gap-2.5 text-[12px] leading-5 text-league-ink"
            >
              <svg
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="mt-1 shrink-0 text-[#54d39a]"
                aria-hidden="true"
              >
                <path d="M20 6L9 17l-5-5" />
              </svg>
              {item}
            </li>
          ))}
        </ul>
      </div>

      <p className="relative text-[9px] font-semibold uppercase tracking-[0.16em] text-league-muted">
        18+ only · Play responsibly · Season 2026
      </p>
    </section>
  );
}

function WaitlistPanel({ siteKey }: { siteKey?: string | null }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [captcha, setCaptcha] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await joinWaitlist({
        email: email.trim(),
        name: name.trim(),
        note: note.trim(),
        source: "signup",
        captcha_token: captcha ?? undefined,
      });
      setDone(true);
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not join the list. Try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (done) {
    return (
      <div>
        <p className="eyebrow">You&apos;re on the list</p>
        <h1 className="font-display mt-2 text-[36px] font-extrabold leading-none tracking-[-0.02em] text-ink">
          We&apos;ll be in touch.
        </h1>
        <p className="mt-3 text-[12.5px] leading-6 text-muted">
          Signups are not open yet. We saved your email and will let you know
          when a slot opens. You can still{" "}
          <Link href="/pricing" className="text-link">
            review the plans
          </Link>
          .
        </p>
      </div>
    );
  }

  return (
    <div>
      <p className="eyebrow">Waitlist</p>
      <h1 className="font-display mt-2 text-[36px] font-extrabold leading-none tracking-[-0.02em] text-ink">
        Signups open soon.
      </h1>
      <p className="mt-3 text-[12.5px] leading-6 text-muted">
        Leave your email and we will tell you when self-serve accounts open.
      </p>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11.5px] leading-5 text-signal"
        >
          {error}
        </div>
      )}

      <form onSubmit={submit} className="mt-6 flex flex-col gap-4">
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
            className="control w-full"
            placeholder="you@example.com"
          />
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
            Name <span className="font-normal normal-case">(optional)</span>
          </span>
          <input
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoComplete="name"
            className="control w-full"
          />
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
            What are you looking for?{" "}
            <span className="font-normal normal-case">(optional)</span>
          </span>
          <textarea
            value={note}
            onChange={(event) => setNote(event.target.value)}
            rows={3}
            maxLength={500}
            className="control w-full py-2"
          />
        </label>

        <Turnstile siteKey={siteKey} onToken={setCaptcha} action="waitlist" />

        <button
          type="submit"
          disabled={submitting}
          className="btn btn-primary min-h-11 w-full text-[12px] font-bold uppercase tracking-[0.06em]"
        >
          {submitting ? "Joining…" : "Join the waitlist"}
        </button>
      </form>
    </div>
  );
}

export function SignupContent() {
  const searchParams = useSearchParams();
  const { user } = useAuth();
  const plan = searchParams.get("plan") ?? "";
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [accessCode, setAccessCode] = useState("");
  const [acceptTerms, setAcceptTerms] = useState(false);
  const [ageConfirmed, setAgeConfirmed] = useState(false);
  const [marketing, setMarketing] = useState(false);
  const [captcha, setCaptcha] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);

  const configQuery = useQuery({
    queryKey: ["public", "config"],
    queryFn: getPublicConfig,
    staleTime: 10 * 60_000,
  });
  const config = configQuery.data;

  const utm = useMemo(
    () => ({
      utm_source: searchParams.get("utm_source") ?? undefined,
      utm_medium: searchParams.get("utm_medium") ?? undefined,
      utm_campaign: searchParams.get("utm_campaign") ?? undefined,
    }),
    [searchParams]
  );

  const passwordsMatch = password === "" || password === confirm;
  const canSubmit =
    !submitting &&
    acceptTerms &&
    ageConfirmed &&
    passwordsMatch &&
    password.length >= 10;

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
    if (!acceptTerms || !ageConfirmed) {
      setError("Accept the terms and confirm your age to continue.");
      return;
    }
    setSubmitting(true);
    try {
      await signup({
        email: email.trim(),
        password,
        name: name.trim(),
        accept_terms: acceptTerms,
        age_confirmed: ageConfirmed,
        marketing_opt_in: marketing,
        captcha_token: captcha ?? undefined,
        access_code: accessCode.trim(),
        ...utm,
      });
      setDone(true);
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not create your account. Try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (configQuery.isLoading) {
    return (
      <div className="mx-auto w-full max-w-[380px]">
        <div className="skeleton h-4 w-24 rounded" />
        <div className="skeleton mt-3 h-10 w-64 rounded" />
        <div className="skeleton mt-6 h-80 w-full rounded-xl" />
      </div>
    );
  }

  if (config && !config.signup_enabled) {
    return <WaitlistPanel siteKey={config.turnstile_site_key} />;
  }

  if (done) {
    return (
      <div>
        <p className="eyebrow">Check your inbox</p>
        <h1 className="font-display mt-2 text-[36px] font-extrabold leading-none tracking-[-0.02em] text-ink">
          Confirm your email.
        </h1>
        <p className="mt-3 text-[12.5px] leading-6 text-muted">
          We sent a confirmation link to{" "}
          <strong className="text-ink">{email.trim()}</strong>. Open it to
          activate your account, then sign in and choose a plan.
        </p>
        <div className="mt-6 rounded-lg border border-line bg-surface-muted/40 p-4">
          <p className="text-[11px] leading-5 text-muted">
            The link expires in 48 hours. If it does not arrive, check spam or{" "}
            <Link
              href={`/verify-email?email=${encodeURIComponent(email.trim())}`}
              className="text-link"
            >
              resend the confirmation
            </Link>
            .
          </p>
        </div>
        <Link href="/login" className="btn btn-primary mt-5 min-h-11 w-full">
          Go to sign in
        </Link>
      </div>
    );
  }

  return (
    <div>
      <div className="mb-7 lg:hidden">
        <Logo href="/" showTagline />
      </div>

      <p className="eyebrow">Create an account</p>
      <h1 className="font-display mt-2 text-[36px] font-extrabold leading-none tracking-[-0.02em] text-ink">
        Start with the board.
      </h1>
      <p className="mt-2.5 text-[12px] leading-5 text-muted">
        No charge until you choose a plan. {plan ? (
          <>
            You selected the{" "}
            <strong className="text-ink capitalize">{plan}</strong> plan.
          </>
        ) : (
          "Every tier includes the full game board."
        )}
      </p>

      {user && (
        <div className="mt-4 rounded-lg border border-court/20 bg-court-soft px-3 py-2.5 text-[11px] leading-5 text-court">
          You are already signed in as {user.email}.{" "}
          <Link href="/dashboard" className="font-semibold underline">
            Open the dashboard
          </Link>
          .
        </div>
      )}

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
            Name
          </span>
          <input
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoComplete="name"
            maxLength={120}
            className="control w-full"
            placeholder="How should we address you?"
          />
        </label>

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
            className="control w-full"
            placeholder="you@example.com"
          />
        </label>

        <div className="grid gap-3.5 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
              Password
            </span>
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="new-password"
              required
              minLength={10}
              maxLength={200}
              className="control w-full"
              placeholder="At least 10 characters"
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
              required
              minLength={10}
              maxLength={200}
              className="control w-full"
              placeholder="Repeat it"
            />
          </label>
        </div>
        {!passwordsMatch && (
          <p className="text-[10.5px] text-signal">
            The passwords do not match yet.
          </p>
        )}

        {config?.signup_requires_access_code && (
          <label className="flex flex-col gap-1.5">
            <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
              Access code
            </span>
            <input
              type="text"
              value={accessCode}
              onChange={(event) => setAccessCode(event.target.value)}
              className="control w-full"
              placeholder="Provided by the PaLaro team"
            />
          </label>
        )}

        <div className="mt-1 space-y-2.5 rounded-lg border border-line bg-surface-muted/30 p-3">
          <label className="flex items-start gap-2.5 text-[10.5px] leading-5 text-muted">
            <input
              type="checkbox"
              checked={acceptTerms}
              onChange={(event) => setAcceptTerms(event.target.checked)}
              className="mt-1 h-3.5 w-3.5 shrink-0 accent-[var(--court)]"
              required
            />
            <span>
              I agree to the{" "}
              <Link href="/legal/terms" className="text-link">
                Terms of Service
              </Link>{" "}
              and{" "}
              <Link href="/legal/privacy" className="text-link">
                Privacy Policy
              </Link>
              .
            </span>
          </label>
          <label className="flex items-start gap-2.5 text-[10.5px] leading-5 text-muted">
            <input
              type="checkbox"
              checked={ageConfirmed}
              onChange={(event) => setAgeConfirmed(event.target.checked)}
              className="mt-1 h-3.5 w-3.5 shrink-0 accent-[var(--court)]"
              required
            />
            <span>
              I am at least {config?.minimum_age ?? 18} years old and I am
              responsible for how I use these predictions.
            </span>
          </label>
          <label className="flex items-start gap-2.5 text-[10.5px] leading-5 text-muted">
            <input
              type="checkbox"
              checked={marketing}
              onChange={(event) => setMarketing(event.target.checked)}
              className="mt-1 h-3.5 w-3.5 shrink-0 accent-[var(--court)]"
            />
            <span>
              Send me product updates and offers. I can unsubscribe at any time.
            </span>
          </label>
        </div>

        <Turnstile
          siteKey={config?.turnstile_site_key}
          onToken={setCaptcha}
          action="signup"
        />

        <button
          type="submit"
          disabled={!canSubmit}
          className="btn btn-primary min-h-11 w-full text-[12px] font-bold uppercase tracking-[0.06em]"
        >
          {submitting ? "Creating your account…" : "Create account"}
        </button>
      </form>

      <p className="mt-4 text-center text-[11px] text-muted">
        Already have an account?{" "}
        <Link href="/login" className="text-link">
          Sign in
        </Link>
      </p>

      <p className="mt-4 text-center text-[9.5px] leading-4 text-muted">
        By creating an account you confirm you are 18 or older. PaLaro is an
        analytics service, not a sportsbook.
      </p>
    </div>
  );
}

/** Split auth shell shared by the public account-creation flow. */
export function SignupForm() {
  return (
    <div className="grid min-h-svh flex-1 bg-surface lg:grid-cols-[minmax(0,1.02fr)_minmax(440px,0.98fr)]">
      <AuthAside />
      <section className="relative flex flex-col justify-center px-5 py-10 sm:px-10 lg:px-12">
        <div className="absolute right-4 top-4">
          <ThemeToggle />
        </div>
        <div className="mx-auto w-full max-w-[420px]">
          <SignupContent />
        </div>
      </section>
    </div>
  );
}
