/** Registration checks for every account type (lib/validation/registration.ts) and the faculty list. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { FACULTIES, facultyLabel, isFacultyCode } from "../../lib/faculties";
import {
  checkDocument,
  checkEmail,
  checkFaculty,
  checkIdNumber,
  checkName,
  checkPassword,
  checkRequired,
  collectErrors,
} from "../../lib/validation/registration";

test("faculty is required and must come from the list", () => {
  assert.equal(checkFaculty(""), "Choose your faculty.");
  assert.equal(checkFaculty("Faculty of Magic"), "Choose a faculty from the list.");
  assert.equal(checkFaculty("engineering"), undefined);
});

test("the 11 USJ faculties match the backend list exactly", () => {
  assert.equal(FACULTIES.length, 11);
  const py = readFileSync(new URL("../../backend/faculties.py", import.meta.url), "utf8");
  const backend = [...py.matchAll(/^\s+"([a-z-]+)": "([^"]+)",$/gm)].map((m) => [m[1], m[2]]);
  assert.deepEqual(backend, FACULTIES.map((f) => [f.code, f.label]));
  assert.equal(facultyLabel("computing"), "Faculty of Computing");
  assert.equal(isFacultyCode("none"), false);
});

// The same field checks each registration form runs before submitting.
const student = { name: "A", email: "a@sjp.ac.lk", password: "secret12", idNumber: "AS/1", faculty: "engineering" };
function studentErrors(over: Partial<typeof student>) {
  const f = { ...student, ...over };
  return collectErrors({
    name: checkName(f.name),
    email: checkEmail(f.email),
    password: checkPassword(f.password),
    idNumber: checkIdNumber(f.idNumber, "University Registration Number"),
    faculty: checkFaculty(f.faculty),
    doc: checkDocument(new File(["x"], "id.pdf"), "Student ID"),
  });
}

test("customer student: faculty joins the other required fields", () => {
  assert.deepEqual(studentErrors({}), {});
  assert.deepEqual(Object.keys(studentErrors({ faculty: "" })), ["faculty"]);
  assert.deepEqual(Object.keys(studentErrors({ email: "nope", faculty: "" })), ["email", "faculty"]);
});

test("customer staff, rider and cafeteria forms do not ask for a faculty", () => {
  const staff = collectErrors({
    name: checkName("Dr. B"),
    email: checkEmail("b@sjp.ac.lk"),
    password: checkPassword("secret12"),
    idNumber: checkIdNumber("AC-1", "Academic Staff ID"),
    extra: checkRequired("Department of Chemistry", "Faculty / Department"),
    doc: checkDocument(new File(["x"], "a.pdf"), "Appointment letter"),
  });
  assert.deepEqual(staff, {});
  const rider = collectErrors({
    name: checkName("Rider"),
    email: checkEmail("r@sjp.ac.lk"),
    password: checkPassword("short"),
    idNumber: checkIdNumber("", "NIC"),
    doc: checkDocument(null, "NIC"),
  });
  assert.deepEqual(Object.keys(rider), ["password", "idNumber", "doc"]);
});
