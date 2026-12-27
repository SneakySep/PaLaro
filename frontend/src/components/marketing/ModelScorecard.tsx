"use client";

import { useQuery } from "@tanstack/react-query";

import { getPublicModel } from "@/lib/api";

function metric(value: number | null | undefined, digits = 3): string {
  return value == null ? "—" : value.toFixed(digits);
}

export function ModelScorecard() {
  const modelQuery = useQuery({
    queryKey: ["public", "model"],
    queryFn: getPublicModel,
    staleTime: 10 * 60_000,
  });
  const model = modelQuery.data;
  const dataThrough = model?.trained_through
    ? new Date(`${model.trained_through}T12:00:00Z`).toLocaleDateString(
        "en-US",
        { month: "short", day: "numeric", year: "numeric" }
      )
    : null;

  return (
    <div>
      <div
        className="grid gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-4"
        aria-busy={modelQuery.isLoading}
      >
        {[
          {
            label: "Hold-out accuracy",
            value:
              model?.accuracy != null
                ? `${(model.accuracy * 100).toFixed(1)}%`
                : "—",
            hint: "Chronological split",
          },
          {
            label: "ROC AUC",
            value: metric(model?.roc_auc),
            hint: "Discrimination",
          },
          {
            label: "Log loss",
            value: metric(model?.log_loss),
            hint: "Lower is better",
          },
          {
            label: "Features",
            value: model?.n_features != null ? String(model.n_features) : "—",
            hint: dataThrough
              ? `Data through ${dataThrough}`
              : model?.version
                ? `v${model.version}`
                : "Model version",
          },
        ].map((item) => (
          <div key={item.label} className="bg-surface px-4 py-4">
            <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-muted">
              {item.label}
            </p>
            <p className="stat-value mt-2 text-[28px] text-ink">
              {modelQuery.isLoading ? "…" : item.value}
            </p>
            <p className="mt-1 text-[11px] leading-4 text-muted">
              {item.hint}
            </p>
          </div>
        ))}
      </div>
      {modelQuery.isError && (
        <p role="status" className="mt-2 text-[11px] leading-4 text-muted">
          Scorecard metrics are temporarily unavailable. The rest of PaLaro is
          still open.
        </p>
      )}
    </div>
  );
}
