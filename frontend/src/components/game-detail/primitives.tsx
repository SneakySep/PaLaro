import type { ReactNode } from "react";

export function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-3.5 py-2.5 text-[12px]">
      <span className="text-muted">{label}</span>
      <span className="text-right font-medium tabular-nums text-ink">
        {value}
      </span>
    </div>
  );
}

export function PanelSkeleton({ label }: { label: string }) {
  return (
    <div aria-busy="true" aria-label={label} className="flex flex-col gap-2">
      <div className="skeleton h-3 w-28 rounded" />
      <div className="skeleton h-9 w-full rounded-md" />
      <div className="skeleton h-9 w-full rounded-md" />
      <div className="skeleton h-9 w-full rounded-md" />
    </div>
  );
}

export function ErrorPanel({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rounded-lg border border-line bg-surface-muted/40 px-4 py-3.5">
      <p className="text-[12px] font-semibold text-ink">{title}</p>
      <p className="mt-1 text-[11.5px] leading-relaxed text-muted">{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn mt-3">
          Try again
        </button>
      )}
    </div>
  );
}

export function StatCell({
  value,
  strong = false,
}: {
  value: string;
  strong?: boolean;
}) {
  return (
    <td
      className={`px-2 py-2 text-right tabular-nums ${
        strong ? "font-semibold text-ink" : "text-muted"
      }`}
    >
      {value}
    </td>
  );
}
