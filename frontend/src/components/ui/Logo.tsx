import Link from "next/link";

interface LogoProps {
  href?: string;
  showTagline?: boolean;
  /** `light` for navy backgrounds, `dark` for the normal page chrome. */
  tone?: "light" | "dark";
  className?: string;
}

/** PaLaro wordmark with a small basketball mark. */
export function Logo({
  href = "/",
  showTagline = false,
  tone = "dark",
  className = "",
}: LogoProps) {
  const light = tone === "light";

  return (
    <Link
      href={href}
      aria-label="PaLaro home"
      className={`group inline-flex items-center gap-2.5 rounded-lg ${className}`}
    >
      <span
        className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] shadow-[0_6px_14px_-8px_var(--court)] ${
          light ? "bg-white/10 text-white ring-1 ring-white/20" : "bg-court text-white"
        }`}
      >
        <svg
          viewBox="0 0 24 24"
          className="h-[21px] w-[21px]"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="8.5" />
          <path d="M3.5 12h17M12 3.5v17" />
          <path d="M6.2 6.2c3.8 1.2 5.8 3.4 5.8 5.8s-2 4.6-5.8 5.8M17.8 6.2c-3.8 1.2-5.8 3.4-5.8 5.8s2 4.6 5.8 5.8" />
        </svg>
      </span>
      <span className="flex flex-col leading-none">
        <span
          className={`font-display text-[23px] font-extrabold tracking-[-0.02em] ${
            light ? "text-white" : "text-ink"
          }`}
        >
          PaLaro<span className="text-signal">.</span>
        </span>
        {showTagline && (
          <span
            className={`mt-1 text-[11px] font-semibold uppercase tracking-[0.16em] ${
              light ? "text-league-muted" : "text-muted"
            }`}
          >
            NBA predictions
          </span>
        )}
      </span>
    </Link>
  );
}
