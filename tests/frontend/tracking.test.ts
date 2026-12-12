import assert from "node:assert/strict";
import { test } from "node:test";

import { checkMobile, normalizeMobile } from "../../lib/validation/registration";

test("rider mobile numbers are Sri Lankan mobiles in E.164, like backend/phone.py", () => {
  for (const raw of ["0771234567", "771234567", "94771234567", "+94 77 123 4567", "(077) 123-4567", "0094771234567"]) {
    assert.equal(normalizeMobile(raw), "+94771234567", raw);
  }
  for (const raw of ["", "0112345678", "+447700900123", "07712345", "abc", "0791234567x"]) {
    assert.equal(normalizeMobile(raw), null, raw);
  }
  assert.equal(checkMobile("077 123 4567"), undefined);
  assert.match(checkMobile("") ?? "", /Enter your mobile/);
  assert.match(checkMobile("12345") ?? "", /Sri Lankan mobile/);
});
