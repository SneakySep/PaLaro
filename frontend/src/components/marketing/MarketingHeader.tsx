"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/components/auth/AuthProvider";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";
import { APP_HOME } from "@/lib/public-routes";

const NAV = [
  { href: "/#product", label: "Product" },
  { href: "/pricing", label: "Pricing" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/legal/terms", label: "Legal" },
];

export function MarketingHeader() {
  const pathname = usePathname();
  const { user, loading } = useAuth();
  const [open, setOpen] = useState(false);

  return (
    <header className="sticky top-0 z-40 border-b border-line bg-surface/90 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-[1200px] items-center gap-3 px-4 sm:px-6 lg:px-8">
        <Logo showTagline className="shrink-0" />

        <nav
          aria-label="Marketing"
          className="ml-6 hidden items-center gap-1 lg:flex"
        >
          {NAV.map((item) => {
            const active =
              item.href === "/pricing"
                ? pathname === "/pricing"
                : item.href.startsWith("/legal")
                  ? pathname.startsWith("/legal")
                  : false;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`rounded-md px-3 py-2 text-[12px] font-medium transition-colors ${
                  active ? "text-ink" : "text-muted hover:text-ink"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="ml-auto flex items-center gap-2">
          <ThemeToggle />
          {loading ? (
            <div className="skeleton h-9 w-24 rounded-lg" />
          ) : user ? (
            <Link href={APP_HOME} className="btn btn-primary min-h-9">
              Open dashboard
            </Link>
          ) : (
            <>
              <Link
                href="/login"
                className="btn btn-ghost hidden min-h-9 sm:inline-flex"
              >
                Sign in
              </Link>
              <Link
                href="/signup"
                className="btn btn-primary hidden min-h-9 sm:inline-flex"
              >
                Get started
              </Link>
            </>
          )}

          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            aria-expanded={open}
            aria-controls="marketing-mobile-nav"
            aria-label={open ? "Close menu" : "Open menu"}
            className="btn min-h-9 w-9 px-0 lg:hidden"
          >
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              aria-hidden="true"
            >
              {open ? (
                <path d="M6 6l12 12M18 6L6 18" />
              ) : (
                <path d="M4 7h16M4 12h16M4 17h16" />
              )}
            </svg>
          </button>
        </div>
      </div>

      {open && (
        <div
          id="marketing-mobile-nav"
          className="border-t border-line bg-surface px-4 pb-4 pt-2 lg:hidden"
        >
          <nav aria-label="Marketing mobile" className="flex flex-col">
            {NAV.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setOpen(false)}
                className="flex min-h-11 items-center rounded-md px-2 text-[13px] font-medium text-ink hover:bg-surface-muted"
              >
                {item.label}
              </Link>
            ))}
          </nav>
          {!user && (
            <div className="mt-2 grid grid-cols-2 gap-2 border-t border-line pt-3">
              <Link
                href="/login"
                onClick={() => setOpen(false)}
                className="btn min-h-11"
              >
                Sign in
              </Link>
              <Link
                href="/signup"
                onClick={() => setOpen(false)}
                className="btn btn-primary min-h-11"
              >
                Get started
              </Link>
            </div>
          )}
        </div>
      )}
    </header>
  );
}
