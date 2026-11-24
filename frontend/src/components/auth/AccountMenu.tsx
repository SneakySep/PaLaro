"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "./AuthProvider";

function initials(name: string, email: string): string {
  const source = name.trim() || email.split("@")[0] || "P";
  const parts = source.split(/[\s._-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export function AccountMenu() {
  const { user, isAdmin, logout } = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", escape);
    };
  }, [open]);

  if (!user) {
    return <div className="skeleton h-9 w-24 rounded-[10px]" />;
  }

  const days = user.days_remaining;

  return (
    <div className="relative" ref={root}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="menu"
        className="flex min-h-11 items-center gap-2 rounded-lg border border-line bg-surface px-2 py-1 text-left transition-colors hover:border-line-strong hover:bg-surface-muted/50 lg:min-h-9"
      >
        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-court text-[10px] font-bold text-white dark:text-[#06101f]">
          {initials(user.name, user.email)}
        </span>
        <span className="hidden min-w-0 flex-col leading-tight sm:flex">
          <span className="max-w-[120px] truncate text-[11px] font-semibold text-ink">
            {user.name || user.email}
          </span>
          <span className="text-[9.5px] text-muted">
            {user.plan.name}
            {days != null ? ` · ${days}d` : ""}
          </span>
        </span>
        <svg
          width="11"
          height="11"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className={`text-muted transition-transform ${open ? "rotate-180" : ""}`}
          aria-hidden="true"
        >
          <path d="M6 9l6 6 6-6" />
        </svg>
      </button>

      {open && (
        <div
          role="menu"
          className="panel absolute right-0 top-full z-50 mt-2 w-64 overflow-hidden p-1.5"
        >
          <div className="px-2.5 py-2">
            <p className="truncate text-[12px] font-semibold text-ink">
              {user.name || user.email}
            </p>
            <p className="truncate text-[10.5px] text-muted">{user.email}</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="rounded-full border border-line bg-surface-muted/60 px-2 py-0.5 text-[9.5px] font-semibold uppercase tracking-[0.08em] text-ink">
                {user.plan.name}
              </span>
              {days != null && (
                <span className="text-[9.5px] text-muted">
                  {days === 0 ? "Expires today" : `${days} days left`}
                </span>
              )}
            </div>
          </div>

          <div className="my-1 border-t border-line" />

          <Link
            href="/account"
            role="menuitem"
            className="flex min-h-11 items-center rounded-md px-2.5 text-[11.5px] font-medium text-ink transition-colors hover:bg-surface-muted lg:min-h-8"
          >
            Account and plan
          </Link>
          {isAdmin && (
            <Link
              href="/admin"
              role="menuitem"
              className="flex min-h-11 items-center rounded-md px-2.5 text-[11.5px] font-medium text-ink transition-colors hover:bg-surface-muted lg:min-h-8"
            >
              User management
            </Link>
          )}
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              void logout().then(() => router.replace("/login"));
            }}
            className="flex min-h-11 w-full items-center rounded-md px-2.5 text-left text-[11.5px] font-medium text-signal transition-colors hover:bg-signal-soft lg:min-h-8"
          >
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}
