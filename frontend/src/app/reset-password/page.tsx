import type { Metadata } from "next";
import { Suspense } from "react";

import { ResetPasswordView } from "@/components/auth/ResetPasswordView";

export const metadata: Metadata = {
  title: "Set a new password — PaLaro",
  description: "Choose a new password for your PaLaro account.",
};

export default function ResetPasswordPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-svh items-center justify-center bg-canvas">
          <div className="skeleton h-24 w-64 rounded-[18px]" />
        </div>
      }
    >
      <ResetPasswordView />
    </Suspense>
  );
}
