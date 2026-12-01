import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Tonight's slate — PaLaro",
  description:
    "NBA game predictions, player props, and correlated parlay pricing.",
};

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return children;
}
