import type { ReactNode } from "react";

/** Page heading for the auth pages: small eyebrow, large display title, calm supporting line. */
export function AuthHeading({
  eyebrow,
  title,
  subtitle,
  icon,
  tone,
}: {
  eyebrow?: ReactNode;
  title: ReactNode;
  subtitle?: ReactNode;
  icon?: ReactNode;
  tone?: string;
}) {
  return (
    <div className="auth-enter" data-tone={tone}>
      {(eyebrow || icon) && (
        <div className="flex items-center gap-2.5">
          {icon && <span className="role-medallion !h-9 !w-9 !rounded-xl">{icon}</span>}
          {eyebrow && (
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--tone,var(--auth-green))]">{eyebrow}</p>
          )}
        </div>
      )}
      <h1 className="mt-3 font-display text-[2rem] font-extrabold leading-[1.08] tracking-[-0.03em] sm:text-[2.35rem]">{title}</h1>
      {subtitle && <p className="mt-2.5 text-[15px] leading-relaxed text-[var(--auth-ink-soft)]">{subtitle}</p>}
    </div>
  );
}
