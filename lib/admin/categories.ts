/**
 * Category buttons for the admin Pending Approvals and Users pages.
 *
 * Rows are grouped by role (Customer, Rider, Cafeteria, Admin), customers by
 * type (Student, Academic, Non-academic), and students by faculty. Pure
 * functions, so the counts on the buttons and the rows shown always agree.
 */
import { FACULTIES } from "../faculties";
import type { CustomerSubRole, Role } from "../types";

export type RoleFilter = Role | "all";
export type GroupFilter = CustomerSubRole | "all";
/** A faculty code, "none" for students registered before faculties were asked, or "all". */
export type FacultyFilter = string;
export const NO_FACULTY = "none";

export type CategoryState = { role: RoleFilter; group: GroupFilter; faculty: FacultyFilter };
export const ALL_CATEGORIES: CategoryState = { role: "all", group: "all", faculty: "all" };

export type Categorised = { role: Role; customerSubRole?: CustomerSubRole; faculty?: string };

export const ROLE_LABEL: Record<Role, string> = { customer: "Customer", courier: "Rider", cafeteria: "Cafeteria", admin: "Admin" };
export const ROLE_ORDER: Role[] = ["customer", "courier", "cafeteria", "admin"];
export const GROUP_LABEL: Record<CustomerSubRole, string> = {
  student: "Student",
  academic: "Academic staff",
  "non-academic": "Non-academic staff",
};
export const GROUP_ORDER: CustomerSubRole[] = ["student", "academic", "non-academic"];

export function matchesRole(row: Categorised, role: RoleFilter) {
  return role === "all" || row.role === role;
}

export function matchesGroup(row: Categorised, group: GroupFilter) {
  return group === "all" || (row.role === "customer" && row.customerSubRole === group);
}

export function facultyOf(row: Categorised): string | undefined {
  if (row.role !== "customer" || row.customerSubRole !== "student") return undefined;
  return row.faculty || NO_FACULTY;
}

export function matchesFaculty(row: Categorised, faculty: FacultyFilter) {
  return faculty === "all" || facultyOf(row) === faculty;
}

export function matchesCategory(row: Categorised, c: CategoryState) {
  return matchesRole(row, c.role) && matchesGroup(row, c.group) && matchesFaculty(row, c.faculty);
}

/** Keeps the state consistent: a group only under Customer, a faculty only under Student. */
export function normaliseCategory(c: Partial<CategoryState>): CategoryState {
  const role = (["all", ...ROLE_ORDER] as string[]).includes(c.role ?? "") ? (c.role as RoleFilter) : "all";
  const group = role === "customer" && GROUP_ORDER.includes(c.group as CustomerSubRole) ? (c.group as GroupFilter) : "all";
  const validFaculty = c.faculty === NO_FACULTY || FACULTIES.some((f) => f.code === c.faculty);
  const faculty = group === "student" && validFaculty ? (c.faculty as string) : "all";
  return { role, group, faculty };
}

function tally<T>(rows: T[], key: (row: T) => string | undefined): Record<string, number> {
  const out: Record<string, number> = {};
  for (const row of rows) {
    const k = key(row);
    if (k !== undefined) out[k] = (out[k] ?? 0) + 1;
  }
  return out;
}

export type CategoryCounts = {
  total: number;
  byRole: Record<string, number>;
  byGroup: Record<string, number>;
  byFaculty: Record<string, number>;
};

/** Counts for every button. Role counts use all rows; group counts customers; faculty counts students. */
export function categoryCounts(rows: Categorised[]): CategoryCounts {
  const customers = rows.filter((r) => r.role === "customer");
  const students = customers.filter((r) => r.customerSubRole === "student");
  return {
    total: rows.length,
    byRole: tally(rows, (r) => r.role),
    byGroup: tally(customers, (r) => r.customerSubRole),
    byFaculty: tally(students, facultyOf),
  };
}

/** Faculty buttons: every faculty in the official order, then "Faculty not set" when any student lacks one. */
export function facultyButtons(counts: CategoryCounts): { code: string; label: string; count: number }[] {
  const list: { code: string; label: string; count: number }[] = FACULTIES.map((f) => ({
    code: f.code,
    label: f.short,
    count: counts.byFaculty[f.code] ?? 0,
  }));
  if (counts.byFaculty[NO_FACULTY]) list.push({ code: NO_FACULTY, label: "Faculty not set", count: counts.byFaculty[NO_FACULTY] });
  return list;
}

/** Approvals: what an admin can do with an application right now. */
export type ApplicationLike = { verificationStatus: "pending" | "approved" | "rejected"; emailVerified?: boolean };

export function awaitingEmail(a: ApplicationLike) {
  return a.verificationStatus === "pending" && a.emailVerified === false;
}

/** Pending, and the applicant confirmed their email (missing emailVerified = demo data, counts as confirmed). */
export function canApprove(a: ApplicationLike) {
  return a.verificationStatus === "pending" && a.emailVerified !== false;
}

export function bulkPlan<T extends ApplicationLike>(shown: T[]): { eligible: T[]; awaitingEmail: T[] } {
  return { eligible: shown.filter(canApprove), awaitingEmail: shown.filter(awaitingEmail) };
}

/** Reads ?role=&group=&faculty= into a consistent state. */
export function categoryFromParams(params: { get(name: string): string | null }): CategoryState {
  return normaliseCategory({
    role: (params.get("role") ?? undefined) as RoleFilter | undefined,
    group: (params.get("group") ?? undefined) as GroupFilter | undefined,
    faculty: params.get("faculty") ?? undefined,
  });
}

/** The query string for a category (empty values left out). */
export function categoryQuery(c: CategoryState, extra: Record<string, string | undefined> = {}): string {
  const p = new URLSearchParams();
  if (c.role !== "all") p.set("role", c.role);
  if (c.group !== "all") p.set("group", c.group);
  if (c.faculty !== "all") p.set("faculty", c.faculty);
  for (const [k, v] of Object.entries(extra)) if (v) p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : "";
}
