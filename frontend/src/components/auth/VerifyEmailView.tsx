"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import {
  ApiError,
  getPublicConfig,
  resendVerification,
  verifyEmail,
} from "@/lib/api";
import { Turnstile } from "./Turnstile";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";

type State = "idle" | "verifying" | "verified" | "error";

export function VerifyEmailView() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const initialEmail = searchParams.get("email") ?? "";
  const [state, setState] = useState<State>(token ? "verifying" : "idle");
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState(initialEmail);
  const [captcha, setCaptcha] = useState<string | null>(null);
  const [resending, setResending] = useState(false);
  const [resent, setResent] = useState(false);
  const started = useRef(false);

  const configQuery = useQuery({
    queryKey: ["public", "config"],
    queryFn: getPublicConfig,
    staleTime: 10 * 60_000,
  });

  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    setState("verifying");
    verifyEmail(token)
      .then(() => {
        setState("verified");
        setError(null);
      })
      .catch((cause) => {
        setState("error");
        setError(
          cause instanceof ApiError
            ? cause.message
            : "We could not confirm that link. Request a new one below."
        );
      });
  }, [token]);

  const resend = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setResent(false);
    setResending(true);
    try {
      await resendVerification(email.trim(), captcha ?? undefined);
      setResent(true);
    } catch (cause) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "Could not resend the confirmation. Try again."
      );
    } finally {
      setResending(false);
    }
  };

  return (
    <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[420px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <div className="absolute right-4 top-4 z-10">
        <ThemeToggle />
      </div>

      <div className="relative flex flex-1 items-center justify-center px-4 py-16">
        <div className="w-full max-w-[460px]">
          <div className="mb-5">
            <Logo href="/" showTagline />
          </div>

          <div className="panel p-6 sm:p-7">
            {state === "verifying" && (
              <div role="status" aria-busy="true">
                <p className="eyebrow">Confirming</p>
                <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
                  Checking your link…
                </h1>
                <p className="mt-3 text-[12px] leading-5 text-muted">
                  This takes a moment. Keep this tab open.
                </p>
                <div className="skeleton mt-6 h-10 w-full rounded-lg" />
              </div>
            )}

            {state === "verified" && (
              <div>
                <p className="eyebrow">Email confirmed</p>
                <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
                  You&apos;re in.
                </h1>
                <p className="mt-3 text-[12px] leading-5 text-muted">
                  Your account is ready. Sign in to choose a 30-day plan and
                  open the board.
                </p>
                <Link
                  href="/login?next=%2Faccount%3Ftab%3Dbilling"
                  className="btn btn-primary mt-5 min-h-11 w-full"
                >
                  Sign in and choose a plan
                </Link>
                <p className="mt-3 text-center text-[10.5px] text-muted">
                  Want to compare tiers first?{" "}
                  <Link href="/pricing" className="text-link">
                    See pricing
                  </Link>
                  .
                </p>
              </div>
            )}

            {(state === "idle" || state === "error") && (
              <div>
                <p className="eyebrow">
                  {state === "error" ? "Link problem" : "Verify email"}
                </p>
                <h1 className="font-display mt-2 text-[32px] font-extrabold leading-none tracking-[-0.02em] text-ink">
                  {state === "error"
                    ? "That link did not work."
                    : "Confirm your email."}
                </h1>
                <p className="mt-3 text-[12px] leading-5 text-muted">
                  {state === "error"
                    ? error
                    : "Enter the address you signed up with and we will send a fresh confirmation link."}
                </p>

                {state === "error" && (
                  <div
                    role="alert"
                    className="mt-4 rounded-lg border border-signal/25 bg-signal-soft px-3 py-2.5 text-[11.5px] leading-5 text-signal"
                  >
                    {error}
                  </div>
                )}

                {resent && (
                  <div
                    role="status"
                    className="mt-4 rounded-lg border border-positive/25 bg-positive-soft px-3 py-2.5 text-[11.5px] leading-5 text-positive"
                  >
                    If that address needs confirmation, a new link is on its
                    way. Check your spam folder too.
                  </div>
                )}

                <form onSubmit={resend} className="mt-5 flex flex-col gap-3.5">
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

                  <Turnstile
                    siteKey={configQuery.data?.turnstile_site_key}
                    onToken={setCaptcha}
                    action="resend-verification"
                  />

                  <button
                    type="submit"
                    disabled={resending}
                    className="btn btn-primary min-h-11 w-full"
                  >
                    {resending ? "Sending…" : "Send a new link"}
                  </button>
                </form>

                <p className="mt-4 text-center text-[10.5px] text-muted">
                  Already confirmed?{" "}
                  <Link href="/login" className="text-link">
                    Sign in
                  </Link>
                  .
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
