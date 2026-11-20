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
        <SiteHeader />
        <div className="flex flex-1 flex-col pb-16 md:pb-0">{children}</div>
        <MobileTabBar />
        <OnboardingTour />
      </div>
    </AuthGate>
  );
}
