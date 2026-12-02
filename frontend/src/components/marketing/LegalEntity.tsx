"use client";

import { useQuery } from "@tanstack/react-query";

import { getPublicConfig } from "@/lib/api";

/**
 * Registered business details for the legal pages.
 *
 * Renders nothing until the operator sets the LEGAL_* environment values, so a
 * deployment that has not completed registration keeps the generic wording.
 */
export function LegalEntity() {
  const configQuery = useQuery({
    queryKey: ["public", "config"],
    queryFn: getPublicConfig,
    staleTime: 10 * 60_000,
  });
  const legal = configQuery.data?.legal;
  if (!legal?.business_name) return null;

  const rows = [
    ["Registered business", legal.business_name],
    ["Registered address", legal.address],
    ["Business registration", legal.registration_number],
    ["TIN", legal.tin],
  ].filter((row): row is [string, string] => Boolean(row[1]));

  return (
    <dl className="legal-entity">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
