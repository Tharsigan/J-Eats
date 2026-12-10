"use client";

import { Button } from "@/components/ui/Button";
import {
  categoryCounts,
  facultyButtons,
  GROUP_LABEL,
  GROUP_ORDER,
  normaliseCategory,
  ROLE_LABEL,
  ROLE_ORDER,
  type Categorised,
  type CategoryState,
} from "@/lib/admin/categories";
import type { Role } from "@/lib/types";

/**
 * Category buttons: role (with counts), then customer type under Customer, then
 * faculty under Student. Counts come from `rows` (already narrowed by status and search).
 */
export function CategoryFilters({
  rows,
  value,
  onChange,
  roles = ROLE_ORDER,
}: {
  rows: Categorised[];
  value: CategoryState;
  onChange: (next: CategoryState) => void;
  /** Roles to offer a button for (Pending Approvals has no Admin applications). */
  roles?: Role[];
}) {
  const counts = categoryCounts(rows);
  const set = (next: Partial<CategoryState>) => onChange(normaliseCategory({ ...value, ...next }));

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Account type">
        <FilterButton active={value.role === "all"} onClick={() => set({ role: "all", group: "all", faculty: "all" })}>
          All · {counts.total}
        </FilterButton>
        {roles.map((r) => (
          <FilterButton key={r} active={value.role === r} onClick={() => set({ role: r, group: "all", faculty: "all" })}>
            {ROLE_LABEL[r]} · {counts.byRole[r] ?? 0}
          </FilterButton>
        ))}
      </div>
      {value.role === "customer" && (
        <div className="flex flex-wrap gap-2 border-l-2 border-border pl-3" role="group" aria-label="Customer type">
          <FilterButton small active={value.group === "all"} onClick={() => set({ group: "all", faculty: "all" })}>
            All customers · {counts.byRole.customer ?? 0}
          </FilterButton>
          {GROUP_ORDER.map((g) => (
            <FilterButton small key={g} active={value.group === g} onClick={() => set({ group: g, faculty: "all" })}>
              {GROUP_LABEL[g]} · {counts.byGroup[g] ?? 0}
            </FilterButton>
          ))}
        </div>
      )}
      {value.group === "student" && (
        <div className="flex flex-wrap gap-2 border-l-2 border-brand/40 pl-3" role="group" aria-label="Faculty">
          <FilterButton small active={value.faculty === "all"} onClick={() => set({ faculty: "all" })}>
            All faculties · {counts.byGroup.student ?? 0}
          </FilterButton>
          {facultyButtons(counts).map((f) => (
            <FilterButton small key={f.code} active={value.faculty === f.code} onClick={() => set({ faculty: f.code })}>
              {f.label} · {f.count}
            </FilterButton>
          ))}
        </div>
      )}
    </div>
  );
}

export function FilterButton({
  active,
  small,
  onClick,
  children,
}: {
  active: boolean;
  small?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <Button
      type="button"
      size="sm"
      variant={active ? "primary" : "outline"}
      aria-pressed={active}
      onClick={onClick}
      className={small ? "h-8 px-3 text-xs" : undefined}
    >
      {children}
    </Button>
  );
}
