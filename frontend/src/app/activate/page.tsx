import type { Metadata } from "next";
import { Suspense } from "react";
import { ActivateForm } from "@/components/auth/ActivateForm";

export const metadata: Metadata = {
  title: "Activate — PaLaro",
};

export default function ActivatePage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-svh items-center justify-center bg-canvas">
          <div className="skeleton h-24 w-64 rounded-[18px]" />
        </div>
      }
    >
      <ActivateForm />
    </Suspense>
  );
}
