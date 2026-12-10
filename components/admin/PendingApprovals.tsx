"use client";

import { CategoryFilters, FilterButton } from "@/components/admin/CategoryFilters";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  awaitingEmail,
  bulkPlan,
  canApprove,
  categoryFromParams,
  categoryQuery,
  matchesCategory,
  type CategoryState,
} from "@/lib/admin/categories";
import {
  bulkApproveApplications,
  fetchVerificationDocument,
  isProtectedDocument,
  listPendingApprovals,
  resendApplicantVerification,
  reviewApplication,
} from "@/lib/api/admin";
import { facultyLabel } from "@/lib/faculties";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { VerificationApplication, VerificationDocument, VerificationStatus } from "@/lib/types";
import { cn, formatWhen } from "@/lib/utils";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

const STATUSES = ["pending", "approved", "rejected", "all"] as const;
type StatusFilter = (typeof STATUSES)[number];

function toneFor(status: VerificationStatus): "warn" | "brand" | "danger" {
  if (status === "approved") return "brand";
  if (status === "rejected") return "danger";
  return "warn";
}

/** Thumbnail for an admin-only document stored by the Flask API (fetched with the admin's token). */
function ProtectedThumbnail({ doc }: { doc: VerificationDocument }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    if (!doc.contentType?.startsWith("image/")) return;
    let objectUrl = "";
    let cancelled = false;
    fetchVerificationDocument(doc.url)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [doc.url, doc.contentType]);
  // eslint-disable-next-line @next/next/no-img-element
  return src ? <img src={src} alt="" className="mt-2 h-20 w-20 rounded-lg object-cover" /> : null;
}

async function openProtectedDocument(doc: VerificationDocument) {
  // Open the tab straight away (inside the click) so pop-up blockers allow it.
  const tab = window.open("", "_blank");
  try {
    const blob = await fetchVerificationDocument(doc.url);
    const objectUrl = URL.createObjectURL(blob);
    if (tab) tab.location.href = objectUrl;
    else window.location.assign(objectUrl);
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  } catch (err) {
    tab?.close();
    throw err;
  }
}

function parseStatus(value: string | null): StatusFilter {
  return (STATUSES as readonly string[]).includes(value ?? "") ? (value as StatusFilter) : "pending";
}

/**
 * The admin Pending Approvals page body. Filters live in the URL
 * (?status=&role=&group=&faculty=), and ?focus=<application id> or ?user=<user id>
 * opens one applicant's card (used by every Review link).
 */
export function PendingApprovals() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const { data: all, reload } = useApi(listPendingApprovals);
  const [status, setStatus] = useState<StatusFilter>(() => parseStatus(params.get("status")));
  const [category, setCategory] = useState<CategoryState>(() => categoryFromParams(params));
  const [q, setQ] = useState("");
  const [focusId, setFocusId] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const { busy: busyId, error, message, run, setError } = useAction();
  const focusRef = useRef<HTMLDivElement | null>(null);
  const focusParam = params.get("focus");
  const userParam = params.get("user");

  // A Review link (?focus= or ?user=): once the list has loaded, show that applicant whatever the
  // filters were. Adjusted during render (not in an effect) so it applies before the first paint.
  const focusKey = all && (focusParam || userParam) ? `${focusParam ?? ""}|${userParam ?? ""}` : "";
  const [handledFocus, setHandledFocus] = useState("");
  if (focusKey && focusKey !== handledFocus) {
    setHandledFocus(focusKey);
    const target =
      all!.find((a) => a.id === focusParam) ??
      all!.find((a) => a.userId === userParam && a.verificationStatus === "pending") ??
      all!.find((a) => a.userId === userParam);
    if (target) {
      setFocusId(target.id);
      setStatus(target.verificationStatus);
      setCategory({ role: "all", group: "all", faculty: "all" });
      setQ("");
    } else {
      setError(userParam && !focusParam ? "No application was found for this account." : "Application not found.");
    }
  }

  useEffect(() => {
    if (focusId && focusRef.current) focusRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [focusId, status, category]);

  function updateUrl(nextStatus: StatusFilter, nextCategory: CategoryState) {
    const query = categoryQuery(nextCategory, { status: nextStatus === "pending" ? undefined : nextStatus });
    router.replace(`${pathname}${query}`, { scroll: false });
  }

  function changeStatus(next: StatusFilter) {
    setStatus(next);
    setFocusId(null);
    updateUrl(next, category);
  }

  function changeCategory(next: CategoryState) {
    setCategory(next);
    setFocusId(null);
    updateUrl(status, next);
  }

  const searched = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!all || !needle) return all ?? [];
    return all.filter((a) => `${a.name} ${a.email} ${a.idNumber ?? ""}`.toLowerCase().includes(needle));
  }, [all, q]);
  const byStatus = useMemo(
    () => (status === "all" ? searched : searched.filter((a) => a.verificationStatus === status)),
    [searched, status],
  );
  const shown = useMemo(() => byStatus.filter((a) => matchesCategory(a, category)), [byStatus, category]);
  const plan = bulkPlan(shown);

  function review(id: string, decision: Exclude<VerificationStatus, "pending">) {
    void run(
      id,
      () => reviewApplication(id, decision),
      (a) => `${a.name} ${decision}. ${decision === "approved" ? "They can sign in now." : ""}`,
    ).then(
      // The mock database refreshes views by itself; the real API needs an explicit reload.
      () => void reload(),
    );
  }

  function resend(app: VerificationApplication) {
    void run(app.id, () => resendApplicantVerification(app.id), (r) => `A new confirmation email is on its way to ${r.email}.`);
  }

  function bulkApprove() {
    const ids = plan.eligible.map((a) => a.id);
    setConfirming(false);
    void run(
      "bulk",
      () => bulkApproveApplications(ids),
      (r) => {
        const skipped = r.skipped.length ? ` ${r.skipped.length} skipped: ${r.skipped.map((s) => `${s.name ?? s.id} (${s.reason})`).join("; ")}` : "";
        return `Approved ${r.approved.length} application${r.approved.length === 1 ? "" : "s"}.${skipped}`;
      },
    ).then(() => void reload());
  }

  if (!all) {
    return (
      <Card>
        <p className="text-sm text-muted">Loading applications…</p>
      </Card>
    );
  }

  const pendingCount = searched.filter((a) => a.verificationStatus === "pending").length;
  const waitingCount = searched.filter(awaitingEmail).length;

  return (
    <div className="space-y-4">
      <Card className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Application status">
            {STATUSES.map((s) => (
              <FilterButton key={s} active={status === s} onClick={() => changeStatus(s)}>
                <span className="capitalize">{s}</span> · {s === "all" ? searched.length : searched.filter((a) => a.verificationStatus === s).length}
              </FilterButton>
            ))}
          </div>
          <label className="ml-auto text-sm font-semibold">
            <span className="sr-only">Search applications</span>
            <input className="field w-64" placeholder="Search name, email or ID" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
        </div>
        {waitingCount > 0 && (
          <p className="text-xs text-muted">
            {pendingCount} pending, of which {waitingCount} {waitingCount === 1 ? "has" : "have"} not confirmed their email yet (they can be approved once they confirm).
          </p>
        )}
        <CategoryFilters rows={byStatus} value={category} onChange={changeCategory} roles={["customer", "courier", "cafeteria"]} />
      </Card>

      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted">
          Showing {shown.length} application{shown.length === 1 ? "" : "s"}
        </p>
        {status === "pending" && plan.eligible.length > 0 && (
          <Button size="sm" disabled={busyId === "bulk"} onClick={() => setConfirming(true)}>
            Approve all shown ({plan.eligible.length})
          </Button>
        )}
      </div>

      {confirming && (
        <ConfirmBulk
          count={plan.eligible.length}
          skipped={plan.awaitingEmail.length}
          onCancel={() => setConfirming(false)}
          onConfirm={bulkApprove}
        />
      )}

      <div className="space-y-4">
        {shown.length === 0 && (
          <Card>
            <p className="text-sm text-muted">No {status === "all" ? "" : status} applications in this category.</p>
          </Card>
        )}
        {shown.map((app) => {
          const waiting = awaitingEmail(app);
          const focused = app.id === focusId;
          return (
            <div
              key={app.id}
              id={`application-${app.id}`}
              ref={focused ? focusRef : undefined}
              data-testid="application-card"
              className={cn("scroll-mt-24 rounded-2xl border border-border bg-surface p-4", focused && "ring-2 ring-brand")}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="font-semibold">{app.name}</p>
                  <p className="text-sm text-muted">
                    {app.email} · {app.role === "courier" ? "rider" : app.role}
                    {app.customerSubRole ? ` · ${app.customerSubRole}` : ""}
                  </p>
                  {app.customerSubRole === "student" && (
                    <p className="text-xs text-muted">{facultyLabel(app.faculty) ?? "Faculty not set"}</p>
                  )}
                  {app.idNumber && <p className="text-xs text-muted">ID · {app.idNumber}</p>}
                  {app.extra && <p className="text-xs text-muted">{app.extra}</p>}
                  <p className="text-xs text-muted">Submitted {formatWhen(app.submittedAt)}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {waiting && <Badge tone="danger">Email not verified</Badge>}
                  <Badge tone={toneFor(app.verificationStatus)}>{app.verificationStatus}</Badge>
                </div>
              </div>
              <ul className="mt-3 space-y-2 text-sm">
                {app.documents.map((doc) => (
                  <li key={`${app.id}-${doc.name}`} className="rounded-xl bg-surface-2/50 px-3 py-2">
                    <p className="font-medium">{doc.kind}</p>
                    <p className="text-xs text-muted">
                      {doc.name}
                      {isProtectedDocument(doc.url) ? (
                        <button
                          type="button"
                          className="ml-2 text-brand"
                          onClick={() =>
                            void openProtectedDocument(doc).catch((err) =>
                              setError(err instanceof Error ? err.message : "Could not open the document."),
                            )
                          }
                        >
                          Open ↗
                        </button>
                      ) : doc.url ? (
                        <a href={doc.url} target="_blank" rel="noreferrer" className="ml-2 text-brand">
                          Open ↗
                        </a>
                      ) : (
                        <span className="ml-2">· file preview not stored in demo</span>
                      )}
                    </p>
                    {isProtectedDocument(doc.url) ? (
                      <ProtectedThumbnail doc={doc} />
                    ) : doc.url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={doc.url} alt="" className="mt-2 h-20 w-20 rounded-lg object-cover" />
                    ) : null}
                  </li>
                ))}
              </ul>
              {app.verificationStatus === "pending" && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button
                    size="sm"
                    disabled={busyId === app.id || !canApprove(app)}
                    title={waiting ? "Approval needs a confirmed email" : undefined}
                    onClick={() => review(app.id, "approved")}
                  >
                    Approve
                  </Button>
                  <Button size="sm" variant="danger" disabled={busyId === app.id} onClick={() => review(app.id, "rejected")}>
                    Reject
                  </Button>
                  {waiting && (
                    <>
                      <Button size="sm" variant="outline" disabled={busyId === app.id} onClick={() => resend(app)}>
                        Resend verification email
                      </Button>
                      <span className="text-xs text-muted">Approval unlocks once they confirm their email.</span>
                    </>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function ConfirmBulk({
  count,
  skipped,
  onCancel,
  onConfirm,
}: {
  count: number;
  skipped: number;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCancel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onCancel}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="bulk-title"
        className="w-full max-w-md rounded-2xl bg-surface p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="bulk-title" className="text-lg font-bold">
          Approve {count} application{count === 1 ? "" : "s"}?
        </h2>
        <p className="mt-2 text-sm text-muted">
          {count} applicant{count === 1 ? "" : "s"} shown will be approved and can sign in straight away. Each gets an approval email.
        </p>
        {skipped > 0 && (
          <p className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">
            {skipped} applicant{skipped === 1 ? " has" : "s have"} not confirmed their email and will be skipped.
          </p>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button autoFocus onClick={onConfirm}>
            Approve {count}
          </Button>
        </div>
      </div>
    </div>
  );
}
