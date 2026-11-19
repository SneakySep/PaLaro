import type { Metadata } from "next";
import { AdminView } from "@/components/auth/AdminView";

export const metadata: Metadata = {
  title: "User management — PaLaro",
};

export default function AdminPage() {
  return <AdminView />;
}
