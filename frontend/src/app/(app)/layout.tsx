import { AuthGate } from "@/components/auth/AuthGate";
import { SiteHeader } from "@/components/layout/SiteHeader";
import { MobileTabBar } from "@/components/layout/MobileTabBar";
import { OnboardingTour } from "@/components/layout/OnboardingTour";

export default function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <AuthGate>
      <div className="flex min-h-svh flex-1 flex-col bg-canvas">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-[60] focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2 focus:text-[12px] focus:font-semibold focus:text-ink focus:shadow-lg"
        >
          Skip to content
        </a>
        <SiteHeader />
        <div
          id="main-content"
          className="flex flex-1 flex-col pb-16 lg:pb-0"
        >
          {children}
        </div>
        <MobileTabBar />
        <OnboardingTour />
      </div>
    </AuthGate>
  );
}
