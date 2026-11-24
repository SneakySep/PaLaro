import type { Metadata } from "next";
import { AccountView } from "@/components/auth/AccountView";

export const metadata: Metadata = {
  title: "Account — PaLaro",
};

export default async function AccountPage({
  searchParams,
}: {
  searchParams: Promise<{ checkout?: string | string[] }>;
}) {
  const { checkout } = await searchParams;
  const checkoutResult =
    checkout === "success" || checkout === "cancelled" ? checkout : null;
  return <AccountView checkoutResult={checkoutResult} />;
}
