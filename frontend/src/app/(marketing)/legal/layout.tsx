import Link from "next/link";

const LINKS = [
  { href: "/legal/terms", label: "Terms of Service" },
  { href: "/legal/privacy", label: "Privacy Policy" },
  { href: "/legal/refunds", label: "Refund Policy" },
];

export default function LegalLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="mx-auto w-full max-w-[1100px] px-4 py-10 sm:px-6 lg:px-8 lg:py-14">
      <div className="grid gap-8 lg:grid-cols-[220px_minmax(0,1fr)] lg:items-start">
        <aside className="lg:sticky lg:top-24">
          <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-muted">
            Legal
          </p>
          <nav aria-label="Legal documents" className="mt-3 flex flex-wrap gap-1.5 lg:flex-col">
            {LINKS.map((link) => (
              <Link
                key={link.href}
                href={link.href}
                className="rounded-md px-2.5 py-2 text-[11.5px] font-medium text-ink transition-colors hover:bg-surface-muted"
              >
                {link.label}
              </Link>
            ))}
          </nav>
          <div className="mt-5 hidden rounded-lg border border-line bg-surface p-3 lg:block">
            <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">
              Effective
            </p>
            <p className="mt-1 text-[11px] font-semibold text-ink">
              1 November 2026
            </p>
            <p className="mt-2 text-[11px] leading-4 text-muted">
              These documents apply to PaLaro accounts and subscriptions.
            </p>
          </div>
        </aside>

        <article className="legal-copy min-w-0 max-w-[760px]">{children}</article>
      </div>
    </div>
  );
}
