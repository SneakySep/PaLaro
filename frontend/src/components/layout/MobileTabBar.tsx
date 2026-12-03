"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense } from "react";

function Icon({
  name,
}: {
  name: "games" | "props" | "teams" | "rankings" | "account";
}) {
  const common = {
    width: 19,
    height: 19,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.9,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
  };

  if (name === "games") {
    return (
      <svg {...common}>
        <circle cx="12" cy="12" r="8.5" />
        <path d="M3.5 12h17M12 3.5v17" />
        <path d="M6.2 6.2c3.8 1.2 5.8 3.4 5.8 5.8s-2 4.6-5.8 5.8M17.8 6.2c-3.8 1.2-5.8 3.4-5.8 5.8s2 4.6 5.8 5.8" />
      </svg>
    );
  }
  if (name === "props") {
    return (
      <svg {...common}>
        <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
      </svg>
    );
  }
  if (name === "teams") {
    return (
      <svg {...common}>
        <rect x="3" y="3" width="7" height="7" rx="1.5" />
        <rect x="14" y="3" width="7" height="7" rx="1.5" />
        <rect x="3" y="14" width="7" height="7" rx="1.5" />
        <rect x="14" y="14" width="7" height="7" rx="1.5" />
      </svg>
    );
  }
  if (name === "rankings") {
    return (
      <svg {...common}>
        <path d="M4 20V12M10 20V7M16 20V10M22 20H2" />
        <path d="M4 9l6-5 6 3 4-5" />
      </svg>
    );
  }
  return (
    <svg {...common}>
      <circle cx="12" cy="8" r="3.5" />
      <path d="M5 20c.8-3.2 3.5-5 7-5s6.2 1.8 7 5" />
    </svg>
  );
}

const ITEMS = [
  {
    href: "/dashboard",
    label: "Games",
    icon: "games" as const,
    tab: null,
  },
  {
    href: "/dashboard?tab=props",
    label: "Props",
    icon: "props" as const,
    tab: "props",
  },
  {
    href: "/rankings",
    label: "Rankings",
    icon: "rankings" as const,
    tab: null,
  },
  { href: "/teams", label: "Teams", icon: "teams" as const, tab: null },
  {
    href: "/account",
    label: "Account",
    icon: "account" as const,
    tab: null,
  },
];

function TabBar() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const tab = searchParams.get("tab");

  return (
    <nav
      aria-label="Primary mobile"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl lg:hidden"
    >
      <ul className="grid grid-cols-5">
        {ITEMS.map((item) => {
          const active =
            item.href === "/teams"
              ? pathname.startsWith("/teams")
              : item.href === "/rankings"
                ? pathname.startsWith("/rankings")
                : item.href === "/account"
                ? pathname === "/account"
                : item.href === "/dashboard"
                  ? pathname.startsWith("/dashboard") && !tab
                  : pathname.startsWith("/dashboard") && tab === item.tab;

          return (
            <li key={item.href} className="relative">
              {active && (
                <span
                  className="absolute inset-x-0 top-0 mx-auto h-[2px] w-8 rounded-full bg-signal"
                  aria-hidden="true"
                />
              )}
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-14 flex-col items-center justify-center gap-1 text-[10px] font-medium transition-colors ${
                  active ? "text-court" : "text-muted"
                }`}
              >
                <Icon name={item.icon} />
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

export function MobileTabBar() {
  return (
    <Suspense fallback={null}>
      <TabBar />
    </Suspense>
  );
}
