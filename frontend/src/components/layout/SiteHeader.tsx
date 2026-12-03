"use client";

import { Suspense } from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { getHealth, getTeams } from "@/lib/api";
import { useAuth } from "@/components/auth/AuthProvider";
import { AccountMenu } from "@/components/auth/AccountMenu";
import { CommandPalette } from "@/components/CommandPalette";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";

interface NavItem {
  href: string;
  label: string;
  match: (pathname: string, tab: string | null) => boolean;
}

const NAV: NavItem[] = [
  {
    href: "/dashboard",
    label: "Games",
    match: (pathname, tab) => pathname.startsWith("/dashboard") && !tab,
  },
  {
    href: "/dashboard?tab=props",
    label: "Props",
    match: (pathname, tab) =>
      pathname.startsWith("/dashboard") && tab === "props",
  },
  {
    href: "/dashboard?tab=browse",
    label: "Archive",
    match: (pathname, tab) =>
      pathname.startsWith("/dashboard") && tab === "browse",
  },
  {
    href: "/teams",
    label: "Teams",
    match: (pathname) => pathname.startsWith("/teams"),
  },
  {
    href: "/rankings",
    label: "Rankings",
    match: (pathname) => pathname.startsWith("/rankings"),
  },
];

function NavLinks({ mobile = false }: { mobile?: boolean }) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const tab = searchParams.get("tab");

  if (mobile) return null;

  return (
    <nav aria-label="Primary" className="hidden h-16 items-center lg:flex">
      {NAV.map((item) => {
        const active = item.match(pathname, tab);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={`relative flex h-16 items-center px-3 text-[12.5px] font-medium transition-colors lg:px-4 ${
              active ? "text-ink" : "text-muted hover:text-ink"
            }`}
          >
            {item.label}
            {active && (
              <span
                className="absolute inset-x-3 bottom-0 h-[2px] rounded-full bg-signal lg:inset-x-4"
                aria-hidden="true"
              />
            )}
          </Link>
        );
      })}
    </nav>
  );
}

function NavFallback() {
  return (
    <div className="hidden h-16 items-center gap-1 lg:flex" aria-hidden="true">
      {NAV.map((item) => (
        <span key={item.href} className="px-3 text-[12.5px] text-muted lg:px-4">
          {item.label}
        </span>
      ))}
    </div>
  );
}

function ApiStatus() {
  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: getHealth,
    refetchInterval: 30_000,
    staleTime: 15_000,
  });

  const state = healthQuery.isLoading
    ? "loading"
    : healthQuery.isError
      ? "error"
      : "ok";

  return (
    <span
      className="hidden items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-[10px] font-semibold text-muted sm:inline-flex"
      title={
        state === "ok"
          ? `API v${healthQuery.data?.version}`
          : state === "error"
            ? "API unreachable"
            : "Connecting to the API"
      }
    >
      <span className="relative flex h-1.5 w-1.5" aria-hidden="true">
        {state === "ok" && (
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-positive opacity-50" />
        )}
        <span
          className={`relative inline-flex h-1.5 w-1.5 rounded-full ${
            state === "ok"
              ? "bg-positive"
              : state === "error"
                ? "bg-signal"
                : "bg-muted"
          }`}
        />
      </span>
      {state === "loading" ? "Connecting" : state === "ok" ? "Live" : "Offline"}
    </span>
  );
}

/**
 * App chrome: the slim league strip plus the main navigation.
 *
 * The strip carries the account's access state and plan, while the white bar
 * stays close to an NBA broadcast header: wordmark, flat nav, red active rule.
 */
export function SiteHeader() {
  const { user } = useAuth();
  const active = user?.status === "active";
  const teamsQuery = useQuery({
    queryKey: ["teams"],
    queryFn: getTeams,
    enabled: active,
  });
  const days = user?.days_remaining;
  const access =
    user == null
      ? null
      : user.status === "active"
        ? { label: "Access active", dot: "bg-[#54d39a]" }
        : user.status === "expired"
          ? { label: "Access ended", dot: "bg-[#e6b450]" }
          : user.status === "scheduled"
            ? { label: "Access scheduled", dot: "bg-[#e6b450]" }
            : user.status === "inactive"
              ? { label: "No active plan", dot: "bg-white/40" }
              : user.status === "pending_verification"
                ? { label: "Verify email", dot: "bg-[#e6b450]" }
                : {
                    label: user.status.replace(/_/g, " "),
                    dot: "bg-[#e45454]",
                  };
  const accessDetail =
    user == null
      ? null
      : user.status === "inactive"
        ? "Choose a plan"
        : user.status === "expired"
          ? "Renew to continue"
          : user.status === "scheduled"
            ? "Starts soon"
            : user.status === "pending_verification"
              ? "Check your inbox"
              : days == null
                ? "No expiry"
                : days === 0
                  ? "Ends today"
                  : `${days} days left`;

  return (
    <header className="sticky top-0 z-40 border-b border-line bg-surface/90 backdrop-blur-xl">
      <div className="bg-league text-league-ink">
        <div className="mx-auto flex h-7 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-8">
          <p className="truncate text-[9px] font-semibold uppercase tracking-[0.18em] text-league-muted">
            <span className="sm:hidden">NBA · Predictions</span>
            <span className="hidden sm:inline">
              NBA predictions · Built for the Philippines
            </span>
          </p>
          <div className="flex shrink-0 items-center gap-3 text-[9px] font-semibold uppercase tracking-[0.14em]">
            {user && access && (
              <>
                <span className="inline-flex items-center gap-1.5">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${access.dot}`}
                    aria-hidden="true"
                  />
                  {access.label}
                </span>
                <span className="hidden text-league-muted sm:inline">
                  {accessDetail}
                </span>
                <span className="rounded-full border border-white/15 bg-white/10 px-2 py-0.5 text-[9px] font-bold tracking-[0.12em]">
                  {user.plan.name}
                </span>
              </>
            )}
          </div>
        </div>
      </div>

      <div className="mx-auto flex h-16 max-w-[1440px] items-center gap-3 px-4 sm:px-8">
        <Logo href="/dashboard" showTagline className="shrink-0" />

        <Suspense fallback={<NavFallback />}>
          <NavLinks />
        </Suspense>

        <div className="ml-auto flex items-center gap-2">
          <ApiStatus />
          <CommandPalette teams={teamsQuery.data ?? []} />
          <ThemeToggle />
          <AccountMenu />
        </div>
      </div>
    </header>
  );
}
