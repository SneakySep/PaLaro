import type { Metadata } from "next";
import { Suspense } from "react";

import { ForgotPasswordView } from "@/components/auth/ForgotPasswordView";

export const metadata: Metadata = {
  title: "Reset password — PaLaro",
  description: "Request a password reset link for your PaLaro account.",
};

export default function ForgotPasswordPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-svh items-center justify-center bg-canvas">
          <div className="skeleton h-24 w-64 rounded-[18px]" />
        </div>
      }
    >
      <ForgotPasswordView />
    </Suspense>
  );
}
