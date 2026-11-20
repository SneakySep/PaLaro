import type { ReactNode } from "react";

interface SectionHeaderProps {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: ReactNode;
  as?: "h1" | "h2";
  size?: "lg" | "md";
  className?: string;
}

/** Consistent page and section heading with the NBA-style eyebrow. */
export function SectionHeader({
  eyebrow,
  title,
  description,
  action,
  as: Heading = "h1",
  size = "lg",
  className = "",
}: SectionHeaderProps) {
  return (
    <div
      className={`flex flex-wrap items-end justify-between gap-4 ${className}`}
    >
      <div className="min-w-0">
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <Heading
          className={`mt-2 font-display font-extrabold leading-[0.95] tracking-[-0.02em] text-ink ${
            size === "lg"
              ? "text-[38px] sm:text-[46px] xl:text-[52px]"
              : "text-[26px] sm:text-[30px]"
          }`}
        >
          {title}
        </Heading>
        {description && (
          <p className="mt-3 max-w-2xl text-[13px] leading-6 text-muted">
            {description}
          </p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
