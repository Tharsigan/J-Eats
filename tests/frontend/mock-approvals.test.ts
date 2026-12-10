/**
 * Integration: the demo (mock) API behind the registration form and the admin
 * Pending Approvals page, run end to end without a browser.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  bulkApproveApplications,
  listPendingApprovals,
  listUsers,
  resendApplicantVerification,
  reviewApplication,
} from "../../lib/api/admin";
import { registerWithDocuments } from "../../lib/api/auth";
import { readDb, writeDb } from "../../lib/mock-db/db";

function form(fields: Record<string, string>) {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) f.set(k, v);
  f.set("verificationDoc", new File(["%PDF"], "id.pdf", { type: "application/pdf" }));
  f.set("verificationDocKind", "Student ID");
  return f;
}

const studentFields = {
  role: "customer",
  customerSubRole: "student",
  name: "Eng Student",
  email: "eng.student@sjp.ac.lk",
  password: "secret12",
  idNumber: "EN/2026/001",
};

test("student registration needs a faculty and stores it", async () => {
  await assert.rejects(registerWithDocuments(form(studentFields)), /Choose your faculty/);
  await assert.rejects(registerWithDocuments(form({ ...studentFields, faculty: "magic" })), /from the list/);
  await registerWithDocuments(form({ ...studentFields, faculty: "engineering" }));
  const app = (await listPendingApprovals()).find((a) => a.email === studentFields.email)!;
  assert.equal(app.faculty, "engineering");
  assert.equal((await listUsers()).find((u) => u.email === studentFields.email)?.faculty, "engineering");
});

test("staff registration ignores a faculty", async () => {
  await registerWithDocuments(
    form({ ...studentFields, customerSubRole: "academic", email: "staff@sjp.ac.lk", idNumber: "AC-9", faculty: "engineering" }),
  );
  assert.equal((await listUsers()).find((u) => u.email === "staff@sjp.ac.lk")?.faculty, undefined);
});

test("unverified applicants are listed but cannot be approved; resend is offered", async () => {
  writeDb((db) => {
    db.applications.find((a) => a.email === studentFields.email)!.emailVerified = false;
  });
  const app = (await listPendingApprovals()).find((a) => a.email === studentFields.email)!;
  assert.equal(app.emailVerified, false);
  await assert.rejects(reviewApplication(app.id, "approved"), /not confirmed their email/);
  assert.deepEqual(await resendApplicantVerification(app.id), { ok: true, email: studentFields.email });
  await assert.rejects(resendApplicantVerification("app_rid_1"), /already confirmed/);
});

test("individual approval and rejection", async () => {
  const approved = await reviewApplication("app_rid_1", "approved");
  assert.equal(approved.verificationStatus, "approved");
  await assert.rejects(reviewApplication("app_rid_1", "rejected"), /already approved/);
  const rejected = await reviewApplication("app_caf_1", "rejected");
  assert.equal(rejected.verificationStatus, "rejected");
});

test("bulk approval approves only eligible applicants and logs the action", async () => {
  const unverified = (await listPendingApprovals()).find((a) => a.email === studentFields.email)!;
  const result = await bulkApproveApplications(["app_cus_pending", "app_cus_ac", unverified.id, "app_rid_1", "missing"]);
  assert.deepEqual(result.approved.map((a) => a.id).sort(), ["app_cus_ac", "app_cus_pending"]);
  assert.deepEqual(result.skipped.map((s) => s.id).sort(), ["app_rid_1", "missing", unverified.id].sort());
  const users = await listUsers();
  assert.equal(users.find((u) => u.id === "u_cus_pending")?.verificationStatus, "approved");
  assert.equal(users.find((u) => u.email === studentFields.email)?.verificationStatus, "pending");
  assert.match(readDb().logs[0].msg, /^Admin bulk-approved 2 of 5 applications: /);
});
