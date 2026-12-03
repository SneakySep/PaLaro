import type { Metadata } from "next";

import { RankingsView } from "@/components/RankingsView";

export const metadata: Metadata = {
  title: "Power rankings — PaLaro",
};

export default function RankingsPage() {
  return <RankingsView />;
}