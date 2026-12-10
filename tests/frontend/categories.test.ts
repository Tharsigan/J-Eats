/** Category buttons on the admin Pending Approvals and Users pages (lib/admin/categories.ts). */
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  bulkPlan,
  canApprove,
  categoryCounts,
  categoryFromParams,
  categoryQuery,
  facultyButtons,
  matchesCategory,
  NO_FACULTY,
  normaliseCategory,
  type Categorised,
} from "../../lib/admin/categories";
import { FACULTIES } from "../../lib/faculties";

const rows: Categorised[] = [
  { role: "customer", customerSubRole: "student", faculty: "engineering" },
  { role: "customer", customerSubRole: "student", faculty: "engineering" },
  { role: "customer", customerSubRole: "student", faculty: "computing" },
  { role: "customer", customerSubRole: "student" }, // registered before faculties were asked
  { role: "customer", customerSubRole: "academic" },
  { role: "customer", customerSubRole: "non-academic" },
  { role: "courier" },
  { role: "courier" },
  { role: "cafeteria" },
  { role: "admin" },
];

const pick = (role: string, group = "all", faculty = "all") =>
  rows.filter((r) => matchesCategory(r, normaliseCategory({ role: role as never, group: group as never, faculty })));

test("counts every role, customer type and faculty", () => {
  const c = categoryCounts(rows);
  assert.equal(c.total, 10);
  assert.deepEqual(c.byRole, { customer: 6, courier: 2, cafeteria: 1, admin: 1 });
  assert.deepEqual(c.byGroup, { student: 4, academic: 1, "non-academic": 1 });
  assert.deepEqual(c.byFaculty, { engineering: 2, computing: 1, [NO_FACULTY]: 1 });
});

test("role, customer type and faculty buttons narrow the rows", () => {
  assert.equal(pick("all").length, 10);
  assert.equal(pick("customer").length, 6);
  assert.equal(pick("courier").length, 2);
  assert.equal(pick("cafeteria").length, 1);
  assert.equal(pick("admin").length, 1);
  assert.equal(pick("customer", "student").length, 4);
  assert.equal(pick("customer", "academic").length, 1);
  assert.equal(pick("customer", "student", "engineering").length, 2);
  assert.equal(pick("customer", "student", "computing").length, 1);
  assert.equal(pick("customer", "student", NO_FACULTY).length, 1);
  assert.equal(pick("customer", "student", "dental-sciences").length, 0);
});

test("state stays consistent: group only under Customer, faculty only under Student", () => {
  assert.deepEqual(normaliseCategory({ role: "courier", group: "student", faculty: "engineering" }), {
    role: "courier",
    group: "all",
    faculty: "all",
  });
  assert.deepEqual(normaliseCategory({ role: "customer", group: "academic", faculty: "engineering" }), {
    role: "customer",
    group: "academic",
    faculty: "all",
  });
  assert.deepEqual(normaliseCategory({ role: "customer", group: "student", faculty: "not-a-faculty" }).faculty, "all");
  assert.deepEqual(normaliseCategory({ role: "nonsense" as never }).role, "all");
});

test("faculty buttons list all 11 faculties in order, plus 'Faculty not set' only when needed", () => {
  const buttons = facultyButtons(categoryCounts(rows));
  assert.equal(buttons.length, 12);
  assert.deepEqual(buttons.slice(0, 11).map((b) => b.code), FACULTIES.map((f) => f.code));
  assert.equal(buttons.find((b) => b.code === "engineering")?.count, 2);
  assert.equal(buttons.at(-1)?.label, "Faculty not set");
  assert.equal(facultyButtons(categoryCounts(rows.slice(0, 3))).length, 11);
});

test("the URL round-trips the category", () => {
  const state = normaliseCategory({ role: "customer", group: "student", faculty: "engineering" });
  const query = categoryQuery(state, { status: "pending" });
  assert.equal(query, "?role=customer&group=student&faculty=engineering&status=pending");
  assert.deepEqual(categoryFromParams(new URLSearchParams(query)), state);
  assert.equal(categoryQuery(normaliseCategory({})), "");
});

test("bulk approval only takes pending applicants with a confirmed email", () => {
  const apps = [
    { id: "a", verificationStatus: "pending" as const, emailVerified: true },
    { id: "b", verificationStatus: "pending" as const, emailVerified: false },
    { id: "c", verificationStatus: "pending" as const }, // demo data: counts as confirmed
    { id: "d", verificationStatus: "approved" as const, emailVerified: true },
    { id: "e", verificationStatus: "rejected" as const, emailVerified: true },
  ];
  const plan = bulkPlan(apps);
  assert.deepEqual(plan.eligible.map((a) => a.id), ["a", "c"]);
  assert.deepEqual(plan.awaitingEmail.map((a) => a.id), ["b"]);
  assert.equal(canApprove(apps[1]), false);
});
