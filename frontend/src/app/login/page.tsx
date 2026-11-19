import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginForm } from "@/components/auth/LoginForm";

export const metadata: Metadata = {
  title: "Sign in — PaLaro",
};

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-svh items-center justify-center bg-canvas">
          <div className="skeleton h-24 w-64 rounded-[18px]" />
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
