"use client";

import { CategoryFilters, FilterButton } from "@/components/admin/CategoryFilters";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { categoryFromParams, categoryQuery, matchesCategory, ROLE_LABEL, type CategoryState } from "@/lib/admin/categories";
import { listUsers, setUserStatus } from "@/lib/api/admin";
import { adminResetMfa } from "@/lib/api/mfa";
import { isLive } from "@/lib/api/client";
import { facultyLabel } from "@/lib/faculties";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { User } from "@/lib/types";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

const STATUSES = ["all", "pending", "approved", "rejected", "suspended"] as const;
type StatusFilter = (typeof STATUSES)[number];

function matchesStatus(u: User, status: StatusFilter) {
  if (status === "all") return true;
  if (status === "suspended") return u.status === "suspended";
  return (u.verificationStatus ?? "approved") === status;
}

export default function AdminUsersPage() {
  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Users"
        title="Every account on the platform."
        subtitle="Jump to a role, customer type or faculty, then suspend or reactivate customer, rider and cafeteria accounts."
      />
      {/* Filters live in the URL (?role=&group=&faculty=&status=), so Overview cards can link straight to a category. */}
      <Suspense
        fallback={
          <Card>
            <p className="text-sm text-muted">Loading accounts…</p>
          </Card>
        }
      >
        <UsersDirectory />
      </Suspense>
    </div>
  );
}

function UsersDirectory() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const { data: users, loading, reload } = useApi(listUsers);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState<CategoryState>(() => categoryFromParams(params));
  const [status, setStatus] = useState<StatusFilter>(() =>
    (STATUSES as readonly string[]).includes(params.get("status") ?? "") ? (params.get("status") as StatusFilter) : "all",
  );
  const { busy, error, message, run } = useAction();

  function updateUrl(nextCategory: CategoryState, nextStatus: StatusFilter) {
    router.replace(`${pathname}${categoryQuery(nextCategory, { status: nextStatus === "all" ? undefined : nextStatus })}`, { scroll: false });
  }

  const searched = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (users ?? []).filter((u) => `${u.name} ${u.email} ${u.idNumber ?? ""} ${u.campusId}`.toLowerCase().includes(needle));
  }, [users, q]);
  const byStatus = useMemo(() => searched.filter((u) => matchesStatus(u, status)), [searched, status]);
  const rows = useMemo(() => byStatus.filter((u) => matchesCategory(u, category)), [byStatus, category]);
  const inCategory = useMemo(() => searched.filter((u) => matchesCategory(u, category)), [searched, category]);

  return (
    <>
      <Card className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Account status">
            {STATUSES.map((s) => (
              <FilterButton
                key={s}
                active={status === s}
                onClick={() => {
                  setStatus(s);
                  updateUrl(category, s);
                }}
              >
                <span className="capitalize">{s}</span> · {inCategory.filter((u) => matchesStatus(u, s)).length}
              </FilterButton>
            ))}
          </div>
          <label className="ml-auto text-sm font-semibold">
            <span className="sr-only">Search accounts</span>
            <input className="field w-64" placeholder="Search name, email or ID" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
        </div>
        <CategoryFilters
          rows={byStatus}
          value={category}
          onChange={(next) => {
            setCategory(next);
            updateUrl(next, status);
          }}
        />
        <p className="text-sm text-muted">
          {rows.length} of {users?.length ?? 0} accounts
        </p>
      </Card>
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      <Card className="overflow-x-auto p-0">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="bg-bg text-muted">
            <tr>
              <th className="px-4 py-3 font-medium">Name</th>
              <th className="font-medium">Role</th>
              <th className="font-medium">ID</th>
              <th className="font-medium">Verification</th>
              <th className="font-medium">Account</th>
              <th className="pr-4 text-right font-medium">Action</th>
            </tr>
          </thead>
          <tbody>
            {loading && !users && (
              <tr>
                <td colSpan={6} className="px-4 py-3 text-muted">
                  Loading accounts…
                </td>
              </tr>
            )}
            {users && rows.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-3 text-muted">
                  No accounts in this category.
                </td>
              </tr>
            )}
            {rows.map((u) => {
              const v = u.verificationStatus ?? "approved";
              const suspended = u.status === "suspended";
              const unverified = u.emailVerified === false;
              return (
                <tr key={u.id} className="border-t border-border" data-testid="user-row">
                  <td className="px-4 py-3">
                    <p className="font-semibold">{u.name}</p>
                    <p className="text-xs text-muted">{u.email}</p>
                  </td>
                  <td>
                    {ROLE_LABEL[u.role]}
                    {u.customerSubRole ? <span className="block text-xs capitalize text-muted">{u.customerSubRole.replace("-", " ")}</span> : null}
                    {u.role === "customer" && u.customerSubRole === "student" ? (
                      <span className="block text-xs text-muted">{facultyLabel(u.faculty) ?? "Faculty not set"}</span>
                    ) : null}
                  </td>
                  <td className="text-muted">{u.idNumber ?? u.campusId}</td>
                  <td>
                    <div className="flex flex-wrap gap-1">
                      <Badge tone={v === "approved" ? "brand" : v === "rejected" ? "danger" : "warn"}>{v}</Badge>
                      {unverified && v === "pending" && <Badge tone="danger">Email not verified</Badge>}
                    </div>
                  </td>
                  <td>
                    <Badge tone={suspended ? "danger" : "soft"}>{suspended ? "Suspended" : "Active"}</Badge>
                  </td>
                  <td className="pr-4 text-right">
                    {isLive("auth") && v !== "pending" && (
                      <Button
                        size="sm"
                        variant="ghost"
                        className="mr-1"
                        disabled={busy === `mfa:${u.id}`}
                        title="Clear two-step verification after you have checked who they are (by phone or in person). Their devices are signed out."
                        onClick={() => {
                          if (!window.confirm(`Reset two-step verification for ${u.name}? Only do this after checking who they are. All their devices will be signed out.`)) return;
                          void run(`mfa:${u.id}`, () => adminResetMfa(u.id), `Two-step verification reset for ${u.name}.`);
                        }}
                      >
                        Reset 2-step
                      </Button>
                    )}
                    {u.role === "admin" ? (
                      <span className="text-xs text-muted">Protected</span>
                    ) : v === "pending" ? (
                      <Link href={`/admin/approvals?user=${encodeURIComponent(u.id)}`} className="text-sm font-semibold text-brand">
                        Review →
                      </Link>
                    ) : (
                      <Button
                        size="sm"
                        variant={suspended ? "primary" : "outline"}
                        disabled={busy === u.id}
                        onClick={() =>
                          void run(u.id, () => setUserStatus(u.id, suspended ? "active" : "suspended"), `${u.name} ${suspended ? "reactivated" : "suspended"}.`).then(
                            // The mock database refreshes views by itself; the real API needs an explicit reload.
                            () => void reload(),
                          )
                        }
                      >
                        {suspended ? "Reactivate" : "Suspend"}
                      </Button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Card>
    </>
  );
}
