"use client";

import { Suspense, useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "./AuthProvider";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";

function FullPageSkeleton({ label }: { label: string }) {
  return (
    <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[500px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <div className="relative flex flex-1 items-center justify-center px-4 py-16">
        <div
          role="status"
          aria-busy="true"
          aria-label={label}
          className="flex flex-col items-center gap-4"
        >
          <Logo href="/" />
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">
            {label}
          </span>
        </div>
      </div>
    </div>
  );
}

function AccessNotice({
  issue,
  onRetry,
  onSignOut,
}: {
  issue: { status: number; code: string | null; message: string };
  onRetry: () => void;
  onSignOut: () => void;
}) {
  const title =
    issue.code === "access_expired"
      ? "Your access has ended"
      : issue.code === "account_suspended"
        ? "Your account is suspended"
        : issue.code === "access_not_started"
          ? "Your access has not started"
          : issue.code === "activation_required"
            ? "Activation required"
            : issue.status === 0
              ? "PaLaro is unreachable"
              : "Account access unavailable";

  return (
    <div className="relative flex min-h-svh flex-1 flex-col bg-league text-league-ink">
      <div
        className="pointer-events-none absolute inset-0 opacity-20"
        aria-hidden="true"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(255,255,255,0.16) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.16) 1px, transparent 1px)",
          backgroundSize: "72px 72px",
          maskImage: "radial-gradient(circle at 50% 35%, black, transparent 78%)",
          WebkitMaskImage:
            "radial-gradient(circle at 50% 35%, black, transparent 78%)",
        }}
      />
      <div className="absolute right-4 top-4 z-10">
        <ThemeToggle />
      </div>
      <div className="relative flex flex-1 items-center justify-center px-4 py-16">
        <div className="w-full max-w-md">
          <div className="mb-5">
            <Logo href="/login" tone="light" showTagline />
          </div>
          <div className="rounded-xl bg-surface p-7 text-ink shadow-[0_40px_90px_-40px_rgb(0_0_0/0.8)]">
            <p className="eyebrow">PaLaro account</p>
            <h1 className="font-display mt-2 text-[30px] font-extrabold leading-[1.02] tracking-[-0.02em] text-ink">
              {title}
            </h1>
            <p className="mt-3 text-[12.5px] leading-6 text-muted">
              {issue.message}
            </p>
            <div className="mt-6 flex flex-wrap gap-2">
              <button type="button" onClick={onRetry} className="btn btn-primary">
                Try again
              </button>
              <button type="button" onClick={onSignOut} className="btn btn-ghost">
                Sign out
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/**
 * Client-side gate for every route inside the ``(app)`` group.
 *
 * The proxy already redirects requests with no session cookie, so this covers
 * the cases a cookie cannot: revoked sessions, expired access, and suspended
 * accounts. The API remains the authority on every request.
 */
function AuthGateInner({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { user, loading, issue, refresh, logout } = useAuth();
  const needsPlan =
    user != null &&
    user.role !== "admin" &&
    (user.status === "inactive" ||
      user.status === "expired" ||
      user.status === "scheduled");

  useEffect(() => {
    if (loading || user || issue) return;
    const current = `${window.location.pathname}${window.location.search}`;
    router.replace(`/login?next=${encodeURIComponent(current)}`);
  }, [loading, user, issue, router]);

  useEffect(() => {
    if (!needsPlan || pathname.startsWith("/account")) return;
    router.replace("/account?tab=billing");
  }, [needsPlan, pathname, router]);

  if (loading) {
    return (
      <div className="relative">
        <div className="absolute right-4 top-4 z-10">
          <ThemeToggle />
        </div>
        <FullPageSkeleton label="Checking your session…" />
      </div>
    );
  }

  if (issue) {
    return (
      <AccessNotice
        issue={issue}
        onRetry={() => void refresh()}
        onSignOut={() => {
          void logout().then(() => router.replace("/login"));
        }}
      />
    );
  }

  if (needsPlan && !pathname.startsWith("/account")) {
    return <FullPageSkeleton label="Opening billing…" />;
  }

  if (!user) {
    return <FullPageSkeleton label="Taking you to sign in…" />;
  }

  return <>{children}</>;
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="relative">
          <div className="absolute right-4 top-4 z-10">
            <ThemeToggle />
          </div>
          <FullPageSkeleton label="Checking your session…" />
        </div>
      }
    >
      <AuthGateInner>{children}</AuthGateInner>
    </Suspense>
  );
}
