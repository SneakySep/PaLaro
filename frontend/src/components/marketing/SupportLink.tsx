"use client";

import { useQuery } from "@tanstack/react-query";

import { getPublicConfig } from "@/lib/api";

/** Renders the configured support address without hard-coding it in copy. */
export function SupportLink({
  className = "text-link",
  fallback = "support@palaro.ph",
}: {
  className?: string;
  fallback?: string;
}) {
  const configQuery = useQuery({
    queryKey: ["public", "config"],
    queryFn: getPublicConfig,
    staleTime: 10 * 60_000,
  });
  const email = configQuery.data?.support_email ?? fallback;
  return (
    <a href={`mailto:${email}`} className={className}>
      {email}
    </a>
  );
}
