import type { Metadata } from "next";
import { AccountView } from "@/components/auth/AccountView";

export const metadata: Metadata = {
  title: "Account — PaLaro",
};

export default function AccountPage() {
  return <AccountView />;
}
