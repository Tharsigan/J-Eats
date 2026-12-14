/** Campus Shield: the password rule and the second sign-in step (lib/api/mfa.ts, lib/validation/registration.ts). */
import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError } from "../../lib/api/client";
import { completeChallenge, isChallenge, setMfaChallengeHandler, type MfaChallenge } from "../../lib/api/mfa";
import { MIN_PASSWORD } from "../../lib/validation/registration";

const challenge: MfaChallenge = {
  mfaRequired: true,
  enrollRequired: false,
  challengeToken: "challenge",
  methods: ["totp"],
  preferred: "totp",
  codeSentTo: null,
  recoveryAvailable: true,
  smsAvailable: false,
  email: "mi••@example.edu",
  smsPhone: null,
  user: { name: "Mira", role: "customer" },
};

test("passwords need at least 8 characters", () => {
  assert.equal(MIN_PASSWORD, 8);
});

test("a challenge is told apart from a signed-in answer", () => {
  assert.equal(isChallenge(challenge), true);
  assert.equal(isChallenge({ user: {}, token: "t" }), false);
  assert.equal(isChallenge({ mfaRequired: "true" }), false);
  assert.equal(isChallenge(null), false);
});

test("without the dialog a challenge never turns into a session", async () => {
  await assert.rejects(completeChallenge(challenge), (err: unknown) => err instanceof ApiError && err.status === 401);
});

test("the dialog's answer is the sign-in result, and cancelling rejects", async () => {
  const signedIn = { user: { id: "u_cus" } as never, token: "session" };
  const off = setMfaChallengeHandler(async (c) => {
    assert.equal(c.challengeToken, "challenge");
    return signedIn;
  });
  assert.deepEqual(await completeChallenge(challenge), signedIn);
  off();
  const off2 = setMfaChallengeHandler(() => Promise.reject(new ApiError(401, "Sign-in cancelled.")));
  await assert.rejects(completeChallenge(challenge), /cancelled/);
  off2();
});
