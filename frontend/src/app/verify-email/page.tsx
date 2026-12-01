import type { Metadata } from "next";
import { Suspense } from "react";

import { VerifyEmailView } from "@/components/auth/VerifyEmailView";

export const metadata: Metadata = {
  title: "Verify email — PaLaro",
  description: "Confirm the email address on your PaLaro account.",
};

export default function VerifyEmailPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-svh items-center justify-center bg-canvas">
          <div className="skeleton h-24 w-64 rounded-[18px]" />
        </div>
      }
    >
      <VerifyEmailView />
    </Suspense>
  );
}
