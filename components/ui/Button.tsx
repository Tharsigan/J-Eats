import { cn } from "@/lib/utils";
import type { ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "navy" | "ghost" | "outline" | "soft" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

/** Shared class list, so links styled as buttons match real buttons exactly. */
export function buttonClass({
  variant = "primary",
  size = "md",
  className,
}: { variant?: ButtonVariant; size?: ButtonSize; className?: string } = {}) {
  return cn(
    "inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-lg font-semibold",
    "transition-[background-color,border-color,color,box-shadow,transform] duration-150 ease-out active:translate-y-px",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)]",
    "disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50",
    size === "sm" && "h-9 px-3.5 text-[13px]",
    size === "md" && "h-10 px-4 text-sm",
    size === "lg" && "h-12 px-6 text-[15px]",
    variant === "primary" && "bg-brand text-on-brand shadow-[0_1px_0_rgba(255,255,255,0.18)_inset,0_1px_2px_rgba(15,29,58,0.18)] hover:bg-brand-hover",
    variant === "navy" && "bg-navy text-on-navy hover:bg-[color-mix(in_srgb,var(--navy)_85%,var(--blue))] dark:bg-surface-3 dark:hover:bg-surface-2",
    variant === "ghost" && "bg-transparent text-text hover:bg-surface-2",
    variant === "outline" && "border border-border-strong bg-surface text-text hover:border-text/30 hover:bg-surface-2",
    variant === "soft" && "bg-brand-soft text-brand hover:bg-[color-mix(in_srgb,var(--brand)_20%,transparent)]",
    variant === "danger" && "bg-danger text-white hover:brightness-110 dark:text-[#2a0705]",
    className,
  );
}

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
};

export function Button({ className, variant = "primary", size = "md", ...props }: Props) {
  return <button className={buttonClass({ variant, size, className })} {...props} />;
}
