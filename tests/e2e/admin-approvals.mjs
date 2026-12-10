/**
 * End-to-end check of registration and the admin approvals flow in a real browser.
 *
 * Needs the app running against the Flask API on a freshly seeded database:
 *   backend:  python app.py            (database: schema.sql + seed.sql + python migrate.py)
 *   frontend: NEXT_PUBLIC_USE_MOCKS=false npm run dev
 *   then:     npm run test:e2e
 *
 * Needs the `playwright` package (installed here, or globally with NODE_PATH=$(npm root -g))
 * and a Chromium it can launch. Settings:
 *   E2E_BASE_URL   default http://localhost:3000
 *   E2E_DB         a command that runs SQL from stdin and prints tab-separated rows,
 *                  used to read the confirmation link from email_outbox
 *                  (default: mariadb -h127.0.0.1 -P3307 -uroot -N j_eats)
 */
import { execSync } from "node:child_process";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

// require() (unlike import) also finds a globally installed playwright through NODE_PATH.
const { chromium } = createRequire(import.meta.url)("playwright");

const BASE = process.env.E2E_BASE_URL ?? "http://localhost:3000";
const DB = process.env.E2E_DB ?? "mariadb -h127.0.0.1 -P3307 -uroot -N j_eats";
const stamp = Date.now().toString(36);
const STUDENT = { name: `E2E Student ${stamp}`, email: `e2e.student.${stamp}@sjp.ac.lk`, id: `EN/${stamp}` };
const STAFF = { name: `E2E Staff ${stamp}`, email: `e2e.staff.${stamp}@sjp.ac.lk`, id: `AC-${stamp}` };
const PDF = { name: "id.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%%EOF\n") };

const sql = (query) => execSync(DB, { input: query, encoding: "utf8" }).trim();
const results = [];
async function step(name, fn) {
  try {
    await fn();
    results.push(`ok   ${name}`);
  } catch (err) {
    results.push(`FAIL ${name}\n     ${String(err?.message ?? err).split("\n")[0]}`);
    throw err;
  }
}

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
const pageErrors = [];
page.on("pageerror", (e) => pageErrors.push(e.message));

try {
  await step("student registration requires a faculty", async () => {
    await page.goto(`${BASE}/register/customer`);
    await page.locator("#name").fill(STUDENT.name);
    await page.locator("#email").fill(STUDENT.email);
    await page.locator("#password").fill("secret12");
    await page.locator("#idNumber").fill(STUDENT.id);
    await page.locator('input[type="file"]').setInputFiles(PDF);
    await page.getByRole("button", { name: "Submit for verification" }).click();
    await page.getByText("Choose your faculty.", { exact: true }).waitFor();
    await page.locator("#faculty").selectOption("engineering");
    await page.getByRole("button", { name: "Submit for verification" }).click();
    await page.getByText("Pending review").waitFor();
  });

  await step("staff registration has no faculty field", async () => {
    await page.goto(`${BASE}/register/customer`);
    await page.getByRole("button", { name: "Academic Staff", exact: true }).click();
    assert.equal(await page.locator("#faculty").count(), 0);
    await page.locator("#name").fill(STAFF.name);
    await page.locator("#email").fill(STAFF.email);
    await page.locator("#password").fill("secret12");
    await page.locator("#idNumber").fill(STAFF.id);
    await page.locator("#extra").fill("Department of Chemistry");
    await page.locator('input[type="file"]').setInputFiles(PDF);
    await page.getByRole("button", { name: "Submit for verification" }).click();
    await page.getByText("Pending review").waitFor();
    assert.equal(sql(`SELECT IFNULL(faculty,'NULL') FROM users WHERE email='${STAFF.email}'`), "NULL");
    assert.equal(sql(`SELECT faculty FROM users WHERE email='${STUDENT.email}'`), "engineering");
  });

  await step("admin signs in and Overview counts pending approvals", async () => {
    await page.goto(`${BASE}/login/admin`);
    await page.locator("form input").nth(1).fill("demo123");
    await page.getByRole("button", { name: "Log in" }).click();
    await page.waitForURL(`${BASE}/admin`);
    const card = page.getByRole("link", { name: /^Pending approvals: \d+$/ });
    await card.waitFor();
    const ready = Number(sql("SELECT COUNT(*) FROM verification_applications a JOIN users u ON u.id=a.user_id WHERE a.verification_status='pending' AND u.email_verified_at IS NOT NULL"));
    assert.equal(await card.getAttribute("aria-label"), `Pending approvals: ${ready}`);
    await page.getByText(/awaiting email/).first().waitFor();
    await card.click();
    await page.waitForURL(`${BASE}/admin/approvals`);
  });

  await step("every admin sidebar item opens its own page", async () => {
    const items = [
      ["Overview", "/admin", "A clear view of campus operations."],
      ["Pending Approvals", "/admin/approvals", "Review account applications."],
      ["Users", "/admin/users", "Every account on the platform."],
      ["Transactions", "/admin/ledger", null],
      ["Finance", "/admin/finance", null],
      ["Reports", "/admin/analytics", null],
      ["System Settings", "/admin/logs", null],
    ];
    for (const [label, path, heading] of items) {
      await page.locator("aside, nav").getByRole("link", { name: label, exact: true }).first().click();
      await page.waitForURL(`${BASE}${path}`);
      const h1 = page.locator("h1").first();
      await h1.waitFor();
      if (heading) assert.equal((await h1.textContent())?.trim(), heading);
    }
  });

  await step("unverified applicant is listed with 'Email not verified' and cannot be approved", async () => {
    await page.goto(`${BASE}/admin/approvals`);
    const card = page.getByTestId("application-card").filter({ hasText: STUDENT.email });
    await card.getByText("Email not verified").waitFor();
    await card.getByText("Faculty of Engineering").waitFor();
    assert.equal(await card.getByRole("button", { name: "Approve" }).isDisabled(), true);
    await card.getByRole("button", { name: "Resend verification email" }).click();
    // Just registered, so the API asks to wait before sending another.
    await page.getByText(/sent a moment ago|on its way/).waitFor();
  });

  await step("category and faculty buttons narrow the list", async () => {
    await page.getByRole("button", { name: /^Customer · \d+$/ }).click();
    await page.getByRole("button", { name: /^Student · \d+$/ }).click();
    const engineering = page.getByRole("button", { name: /^Engineering · \d+$/ });
    const expected = Number((await engineering.textContent()).match(/(\d+)$/)[1]);
    await engineering.click();
    await page.waitForURL(/role=customer&group=student&faculty=engineering/);
    const cards = await page.getByTestId("application-card").allTextContents();
    assert.ok(expected >= 1 && cards.length === expected);
    assert.ok(cards.every((t) => t.includes("Faculty of Engineering")));
    await page.getByRole("button", { name: /^Rider · \d+$/ }).click();
    const riders = await page.getByTestId("application-card").allTextContents();
    assert.ok(riders.length > 0 && riders.every((t) => t.includes("rider")));
  });

  await step("Users page: category buttons and Review opens the applicant", async () => {
    await page.goto(`${BASE}/admin/users`);
    await page.getByRole("button", { name: /^Customer · \d+$/ }).click();
    await page.getByRole("button", { name: /^Student · \d+$/ }).click();
    await page.getByRole("button", { name: /^Faculty not set · \d+$/ }).waitFor();
    const row = page.getByTestId("user-row").filter({ hasText: STUDENT.email });
    await row.getByText("Email not verified").waitFor();
    await row.getByRole("link", { name: "Review →" }).click();
    await page.waitForURL(/\/admin\/approvals\?user=/);
    const focused = page.locator('[data-testid="application-card"].ring-2');
    await focused.waitFor();
    assert.match(await focused.textContent(), new RegExp(STUDENT.email.replace(/\./g, "\\.")));
  });

  await step("after email confirmation the applicant can be approved", async () => {
    const body = sql(`SELECT body_text FROM email_outbox WHERE to_email='${STUDENT.email}' AND kind='verify_email' ORDER BY id DESC LIMIT 1`);
    const link = body.match(/https?:\/\/\S+\/verify-email\?token=[\w-]+/)?.[0];
    assert.ok(link, "no confirmation link in email_outbox");
    const confirm = await browser.newPage();
    await confirm.goto(link.replace(/^https?:\/\/[^/]+/, BASE));
    await confirm.getByText(/confirmed/i).first().waitFor();
    await confirm.close();
    await page.goto(`${BASE}/admin/approvals?user=${encodeURIComponent(sql(`SELECT id FROM users WHERE email='${STUDENT.email}'`))}`);
    const card = page.locator('[data-testid="application-card"].ring-2');
    await card.waitFor();
    assert.equal(await card.getByText("Email not verified").count(), 0);
    await card.getByRole("button", { name: "Approve" }).click();
    await page.getByText(`${STUDENT.name} approved.`, { exact: false }).waitFor();
  });

  await step("bulk approval asks for confirmation, skips unverified and is logged", async () => {
    await page.goto(`${BASE}/admin/approvals?role=customer`);
    const bulk = page.getByRole("button", { name: /^Approve all shown \(\d+\)$/ });
    await bulk.waitFor();
    const count = Number((await bulk.textContent()).match(/\((\d+)\)/)[1]);
    await bulk.click();
    const dialog = page.getByRole("dialog");
    await dialog.getByText(`Approve ${count} application${count === 1 ? "" : "s"}?`).waitFor();
    await dialog.getByText(/not confirmed their email and will be skipped/).waitFor();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    assert.equal(await page.getByRole("dialog").count(), 0);
    await bulk.click();
    await page.getByRole("dialog").getByRole("button", { name: `Approve ${count}` }).click();
    await page.getByText(new RegExp(`^Approved ${count} application`)).waitFor();
    assert.equal(sql(`SELECT verification_status FROM users WHERE email='${STAFF.email}'`), "pending"); // email not confirmed
    assert.match(sql("SELECT message FROM system_logs WHERE message LIKE 'Admin bulk-approved%' ORDER BY created_at DESC LIMIT 1"), new RegExp(`^Admin bulk-approved ${count} of ${count}`));
  });

  await step("old /admin#pending-approvals links land on the new page", async () => {
    await page.goto(`${BASE}/admin#pending-approvals`);
    await page.waitForURL(`${BASE}/admin/approvals`);
  });

  await step("no uncaught errors in the browser", async () => {
    assert.deepEqual(pageErrors, []);
  });
} catch {
  await page.screenshot({ path: "e2e-failure.png", fullPage: true }).catch(() => undefined);
} finally {
  await browser.close();
  console.log(results.join("\n"));
  if (results.some((r) => r.startsWith("FAIL"))) process.exit(1);
}
