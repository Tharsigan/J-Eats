import { cn } from "@/lib/utils";

export function SegmentedControl<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: React.ReactNode }[];
}) {
  return (
    <div className="grid grid-cols-2 gap-3">
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          aria-pressed={value === opt.value}
          onClick={() => onChange(opt.value)}
          className={cn(
            "rounded-xl border px-4 py-3.5 text-left text-sm font-semibold transition-colors duration-150",
            value === opt.value
              ? "border-brand bg-brand-soft text-text shadow-[0_0_0_1px_var(--brand)_inset]"
              : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
          )}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}
