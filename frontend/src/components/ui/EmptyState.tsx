import type { ReactNode } from "react";

interface EmptyStateProps {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}

/** Friendly empty state with a basketball mark instead of a blank panel. */
export function EmptyState({
  title,
  description,
  action,
  className = "",
}: EmptyStateProps) {
  return (
    <div
      className={`panel flex flex-col items-center px-6 py-12 text-center ${className}`}
    >
      <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-court-soft text-court">
        <svg
          viewBox="0 0 24 24"
          className="h-6 w-6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="8.5" />
          <path d="M3.5 12h17M12 3.5v17" />
          <path d="M6.2 6.2c3.8 1.2 5.8 3.4 5.8 5.8s-2 4.6-5.8 5.8M17.8 6.2c-3.8 1.2-5.8 3.4-5.8 5.8s2 4.6 5.8 5.8" />
        </svg>
      </span>
      <p className="mt-4 font-display text-[20px] font-bold tracking-[-0.01em] text-ink">
        {title}
      </p>
      {description && (
        <p className="mt-1.5 max-w-sm text-[12.5px] leading-5 text-muted">
          {description}
        </p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
