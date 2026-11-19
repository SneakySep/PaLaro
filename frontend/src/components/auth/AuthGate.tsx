"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "./AuthProvider";
import { ThemeToggle } from "@/components/ui/ThemeToggle";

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
          className="flex flex-col items-center gap-3"
        >
          <span className="font-display text-[28px] font-semibold tracking-[-0.01em] text-ink">
            PaLaro
          </span>
          <span className="text-[12px] text-muted">{label}</span>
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
    <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[500px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <div className="relative flex flex-1 items-center justify-center px-4 py-16">
        <div className="panel w-full max-w-md p-7">
          <p className="text-[10.5px] font-semibold uppercase tracking-[0.15em] text-muted">
            PaLaro account
          </p>
          <h1 className="mt-2 font-display text-[30px] font-semibold leading-none tracking-[-0.015em] text-ink">
            {title}
          </h1>
          <p className="mt-3 text-[12.5px] leading-6 text-muted">
            {issue.message}
          </p>
          <div className="mt-6 flex flex-wrap gap-2">
            <button type="button" onClick={onRetry} className="btn">
              Try again
            </button>
            <button type="button" onClick={onSignOut} className="btn btn-ghost">
              Sign out
            </button>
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
export function AuthGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { user, loading, issue, refresh, logout } = useAuth();

  useEffect(() => {
    if (loading || user || issue) return;
    const current = `${window.location.pathname}${window.location.search}`;
    router.replace(`/login?next=${encodeURIComponent(current)}`);
  }, [loading, user, issue, router]);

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

  if (!user) {
    return <FullPageSkeleton label="Taking you to sign in…" />;
  }

  return <>{children}</>;
}
