import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "@/components/ui/Logo";

/** Centered card used by the single-action auth flows. */
export function AuthCardShell({
  children,
  width = "max-w-[460px]",
}: {
  children: React.ReactNode;
  width?: string;
}) {
  return (
    <div className="relative flex min-h-svh flex-1 flex-col bg-canvas">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[420px] overflow-hidden">
        <div className="court-lines" />
      </div>
      <div className="absolute right-4 top-4 z-10">
        <ThemeToggle />
      </div>

      <div className="relative flex flex-1 items-center justify-center px-4 py-16">
        <div className={`w-full ${width}`}>
          <div className="mb-5">
            <Logo href="/" showTagline />
          </div>
          <div className="panel p-6 sm:p-7">{children}</div>
          <p className="mt-4 text-center text-[9.5px] font-semibold uppercase tracking-[0.14em] text-muted">
            18+ only · Play responsibly · Season 2026
          </p>
        </div>
      </div>
    </div>
  );
}
