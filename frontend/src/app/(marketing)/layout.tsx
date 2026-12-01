import { MarketingFooter } from "@/components/marketing/MarketingFooter";
import { MarketingHeader } from "@/components/marketing/MarketingHeader";

export default function MarketingLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-svh flex-1 flex-col bg-canvas">
      <MarketingHeader />
      <main id="main-content" className="flex flex-1 flex-col">
        {children}
      </main>
      <MarketingFooter />
    </div>
  );
}
