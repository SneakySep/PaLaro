import type { Metadata } from "next";
import { Suspense } from "react";

import { SignupForm } from "@/components/auth/SignupForm";

export const metadata: Metadata = {
  title: "Create an account — PaLaro",
  description:
    "Create a PaLaro account and choose a 30-day NBA analytics plan.",
};

export default function SignupPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-svh items-center justify-center bg-canvas">
          <div className="skeleton h-24 w-64 rounded-[18px]" />
        </div>
      }
    >
      <SignupForm />
    </Suspense>
  );
}
