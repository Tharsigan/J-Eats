import { cn } from "@/lib/utils";

type Props = {
  active?: boolean;
  disabled?: boolean;
  onClick?: () => void;
  children: React.ReactNode;
  className?: string;
};

export function Chip({ active, disabled, onClick, children, className }: Props) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "rounded-xl border px-4 py-3 text-left text-sm font-medium transition-colors duration-150",
        active
          ? "border-brand bg-brand-soft text-text shadow-[0_0_0_1px_var(--brand)_inset]"
          : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
        disabled && "cursor-not-allowed opacity-40 hover:border-border hover:text-muted",
        className,
      )}
    >
      {children}
    </button>
  );
}
