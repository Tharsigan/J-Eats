# J-Eats requirement traceability matrix

**Version:** `main` at commit `0d34a92`, execution cycle 9 December 2026
**Related:** [test cases](test-cases.md), [execution report](test-execution-report.md)

## 1. Documentation gap: no requirement IDs

The project has no formal requirement identification system. The closest
existing items are:

- **Objectives O1 to O9** in `docs/project-report.md` §3 (numbered, from the
  proposal);
- an untagged **functional requirements table** in `project-report.md` §6.1
  (by area: Accounts, Customer, Cafeteria, Rider, Admin, System);
- an untagged list of **non-functional requirements** in §6.2 (security,
  consistency, usability, maintainability);
- the Joe assistant's behaviour, described in `docs/joe-assistant.md`
  (the AI assistant is listed as in scope in `project-report.md` §4 but is
  not in the §6.1 table).

Without IDs, test results cannot be traced back to requirements, and
coverage gaps are invisible. This is recorded as a documentation gap.

## 2. Proposed ID convention

The IDs below are **proposed**, not taken from an existing document. Each one
is derived one-to-one from an item already written in the sources above; no
new requirement was invented, except `NFR-PER-01`, which is added only to make
the missing performance requirement visible.

| Pattern | Meaning | Source |
| --- | --- | --- |
| `FR-ACC-NN` | Accounts | project-report §6.1, "Accounts" row |
| `FR-CUS-NN` | Customer | §6.1, "Customer" row |
| `FR-CAF-NN` | Cafeteria | §6.1, "Cafeteria" row |
| `FR-RID-NN` | Rider (courier) | §6.1, "Rider" row |
| `FR-ADM-NN` | Administrator | §6.1, "Admin" row |
| `FR-SYS-NN` | System-wide | §6.1, "System" row |
| `FR-AI-NN` | Joe AI assistant | joe-assistant.md |
| `NFR-SEC/CON/USA/MNT-NN` | Security, consistency, usability, maintainability | §6.2 |
| `NFR-PER-NN` | Performance | not in the sources (gap) |
| `O1` to `O9` | Project objectives (kept as the top layer) | §3 |

Rules: numbers are two digits and never reused; a retired requirement keeps
its ID with status "withdrawn"; new requirements take the next free number in
their area. Once the team accepts the IDs, they should be added to
`project-report.md` §6 and, optionally, tagged on pytest tests (for example
with a `@pytest.mark.req("FR-CUS-06")` marker).

## 3. Matrix

Status per requirement: **Tested** = every linked case PASS; **Partly
tested** = at least one PASS and at least one NOT TESTED; **Not tested** =
cases exist but none was executed; **No coverage** = no test case.

| Requirement ID (proposed) | Requirement Description | Source | Objective | Test Case IDs | Testing Status |
| --- | --- | --- | --- | --- | --- |
| FR-ACC-01 | Register by role (customer, rider, cafeteria) with identity documents | project-report §6.1 | O9 | TC-80, TC-81, TC-82, TC-83, TC-84 | Tested: 5 PASS |
| FR-ACC-02 | Confirm email address before an application is reviewed | project-report §6.1 | O9 | TC-11, TC-85 | Tested: 2 PASS |
| FR-ACC-03 | Administrator approval of new accounts | project-report §6.1 | O9 | TC-05, M5 | Partly tested: 1 PASS, 1 NOT TESTED |
| FR-ACC-04 | Sign in (email or campus ID), sign out, manage own profile | project-report §6.1 | O9 | TC-01, TC-02, TC-04, TC-07, TC-09, M3, M4, TC-92 | Partly tested: 6 PASS, 2 NOT TESTED |
| FR-ACC-05 | Reset and change password | project-report §6.1 | O9 | TC-12, TC-86 | Tested: 2 PASS |
| FR-ACC-06 | Suspend accounts | project-report §6.1 | O9 | TC-06 | Tested: 1 PASS |
| FR-CUS-01 | Browse and filter the menu | project-report §6.1 | O1 | TC-100 | Tested: 1 PASS |
| FR-CUS-02 | See live stock and queue lengths | project-report §6.1 | O2 | TC-72 | Tested: 1 PASS |
| FR-CUS-03 | Shopping cart | project-report §6.1 | O1 | TC-106, TC-107, TC-108, TC-109 | **Not tested** (4 case(s) NOT TESTED) |
| FR-CUS-04 | Choose pickup or delivery | project-report §6.1 | O1, O5 | TC-21, TC-22 | Tested: 2 PASS |
| FR-CUS-05 | Time slots and pre-orders | project-report §6.1 | O1 | TC-113 | Tested: 1 PASS |
| FR-CUS-06 | Pay by wallet, card or cash (cash before 11 AM) | project-report §6.1 | O6 | TC-20, TC-25, M8, TC-50, TC-51, TC-52, TC-53, TC-55, TC-57, TC-116, TC-117, M7, M11, M12, M13 | Partly tested: 10 PASS, 5 NOT TESTED |
| FR-CUS-07 | Promo codes | project-report §6.1 | O6 | TC-27, TC-28, M14 | Partly tested: 2 PASS, 1 NOT TESTED |
| FR-CUS-08 | Track an order | project-report §6.1 | O1 | TC-115 | Tested: 1 PASS |
| FR-CUS-09 | Cancel and reschedule an order | project-report §6.1 | O1 | TC-29, TC-110 | Tested: 2 PASS |
| FR-CUS-10 | Receipts | project-report §6.1 | O6 | TC-111 | Tested: 1 PASS |
| FR-CUS-11 | Rate meals, delivery and cleanliness | project-report §6.1 | O4 | TC-73, TC-74, TC-75 | Tested: 3 PASS |
| FR-CUS-12 | Favourites | project-report §6.1 | O1 | TC-105 | Tested: 1 PASS |
| FR-CUS-13 | Dietary preferences | project-report §6.1 | O1 | TC-76, TC-89 | Tested: 2 PASS |
| FR-CUS-14 | Saved addresses | project-report §6.1 | O5 | TC-90, TC-91 | Tested: 2 PASS |
| FR-CUS-15 | Campus map | project-report §6.1 | O3 | TC-93 | Tested: 1 PASS |
| FR-CUS-16 | Support fundraising stalls | project-report §6.1 | — | TC-94 | Tested: 1 PASS |
| FR-CAF-01 | Open and close the cafeteria | project-report §6.1 | O7 | TC-95, TC-98 | Tested: 2 PASS |
| FR-CAF-02 | Menu items with photos, prices and dietary labels | project-report §6.1 | O7 | TC-101, TC-102, TC-103 | Tested: 3 PASS |
| FR-CAF-03 | Stock control and low-stock alerts | project-report §6.1 | O2, O7 | TC-70, TC-71, TC-104, TC-23, M9 | Partly tested: 4 PASS, 1 NOT TESTED |
| FR-CAF-04 | Accept, prepare, ready and reject orders | project-report §6.1 | O7 | TC-32, TC-30, TC-112 | Tested: 3 PASS |
| FR-CAF-05 | Queue slider (broadcast queue length) | project-report §6.1 | O7 | TC-97 | Tested: 1 PASS |
| FR-CAF-06 | Cafeteria earnings | project-report §6.1 | O7 | TC-99 | Tested: 1 PASS |
| FR-CAF-07 | Cafeteria analytics | project-report §6.1 | O7, O8 | TC-170 | Tested: 1 PASS |
| FR-RID-01 | Rider online switch | project-report §6.1 | O5 | TC-119 | Tested: 1 PASS |
| FR-RID-02 | Job board | project-report §6.1 | O5 | TC-40, TC-124, TC-126 | Partly tested: 2 PASS, 1 NOT TESTED |
| FR-RID-03 | Accept or decline a job | project-report §6.1 | O5 | TC-45, TC-120, TC-41 | Tested: 3 PASS |
| FR-RID-04 | Pick up an order | project-report §6.1 | O5 | TC-42 | Tested: 1 PASS |
| FR-RID-05 | Complete delivery with a handover code | project-report §6.1 | O5 | TC-43 | Tested: 1 PASS |
| FR-RID-06 | Rider earnings | project-report §6.1 | O5 | TC-123 | Tested: 1 PASS |
| FR-RID-07 | Payout requests | project-report §6.1 | O5 | TC-61 | Tested: 1 PASS |
| FR-RID-08 | Rider performance | project-report §6.1 | O5, O8 | TC-122 | Tested: 1 PASS |
| FR-ADM-01 | Review and approve applications | project-report §6.1 | O9 | TC-13, TC-96, TC-161 | Tested: 3 PASS |
| FR-ADM-02 | Manage users | project-report §6.1 | O9 | TC-162 | Tested: 1 PASS |
| FR-ADM-03 | View orders and override status | project-report §6.1 | O9 | TC-114, TC-125 | Tested: 2 PASS |
| FR-ADM-04 | Ledger | project-report §6.1 | O6 | TC-118, TC-163 | Tested: 2 PASS |
| FR-ADM-05 | Finance: settlements, payouts, commission, promo codes | project-report §6.1 | O6 | TC-62 | Tested: 1 PASS |
| FR-ADM-06 | Reports and CSV export | project-report §6.1 | O8 | TC-166, TC-79, TC-169, TC-171 | Tested: 4 PASS |
| FR-ADM-07 | Platform settings | project-report §6.1 | O9 | TC-26, TC-165, TC-167 | Tested: 3 PASS |
| FR-ADM-08 | Manage fundraising stalls | project-report §6.1 | — | TC-168 | Tested: 1 PASS |
| FR-SYS-01 | Notifications (in-app, live, email) | project-report §6.1 | — | TC-77, TC-78, TC-127, TC-128, TC-129, TC-131, TC-132 | Tested: 7 PASS |
| FR-SYS-02 | Background timeouts | project-report §6.1 | — | TC-31, TC-46 | Tested: 2 PASS |
| FR-SYS-03 | Audit logs | project-report §6.1 | — | TC-164 | Tested: 1 PASS |
| FR-AI-01 | Joe answers food and menu questions from live data | joe-assistant.md; project-report §4 (AI assistant in scope) | — | TC-133, TC-134, TC-135, TC-143, TC-151, TC-152, TC-157 | Tested: 7 PASS |
| FR-AI-02 | Joe answers about the user's own orders, wallet, payments and earnings only | joe-assistant.md; project-report §4 (AI assistant in scope) | — | TC-136, TC-137, TC-154, TC-155 | Tested: 4 PASS |
| FR-AI-03 | Joe answers how-to questions from the knowledge base and refuses out-of-scope ones | joe-assistant.md; project-report §4 (AI assistant in scope) | — | TC-138, TC-141 | Tested: 2 PASS |
| FR-AI-04 | Joe replies in the user's language (English, Tamil; Sinhala beta) | joe-assistant.md; project-report §4 (AI assistant in scope) | — | TC-142, TC-158, TC-159 | Partly tested: 1 PASS, 2 NOT TESTED |
| FR-AI-05 | Joe privacy: consent notice, redaction, deletion, retention | joe-assistant.md; project-report §4 (AI assistant in scope) | — | TC-145, TC-147, TC-150 | Tested: 3 PASS |
| FR-AI-06 | Joe limits, failure handling and admin controls | joe-assistant.md; project-report §4 (AI assistant in scope) | — | TC-144, TC-148, TC-149, TC-153 | Tested: 4 PASS |
| NFR-SEC-01 | Hashed passwords | project-report §6.2 | — | TC-174, TC-177 | Partly tested: 1 PASS, 1 NOT TESTED |
| NFR-SEC-02 | Signed tokens and secret handling | project-report §6.2 | — | TC-08, TC-88, TC-54, TC-146, TC-156 | Tested: 5 PASS |
| NFR-SEC-03 | Role checks on every route | project-report §6.2 | O9 | TC-03, TC-14, TC-87, TC-121, TC-139, TC-140, TC-160, TC-172, TC-175, M6, M15 | Partly tested: 9 PASS, 2 NOT TESTED |
| NFR-SEC-04 | Rate limits | project-report §6.2 | — | TC-10, TC-44, TC-173 | Tested: 3 PASS |
| NFR-SEC-05 | Parameterised SQL | project-report §6.2 | — | — | **No coverage** |
| NFR-CON-01 | Every multi-step change in one database transaction | project-report §6.2 | — | TC-24, M10, TC-130 | Partly tested: 2 PASS, 1 NOT TESTED |
| NFR-CON-02 | Every money movement in a ledger that reconciles | project-report §6.2 | O6 | TC-56, TC-58, TC-59, TC-60, M16 | Partly tested: 4 PASS, 1 NOT TESTED |
| NFR-USA-01 | Responsive layout for phones | project-report §6.2 | — | TC-185, TC-187, TC-189 | **Not tested** (3 case(s) NOT TESTED) |
| NFR-USA-02 | Light and dark themes | project-report §6.2 | — | TC-186 | **Not tested** (1 case(s) NOT TESTED) |
| NFR-USA-03 | Clear error messages | project-report §6.2 | — | TC-176 | Tested: 1 PASS |
| NFR-MNT-01 | Typed frontend | project-report §6.2 | — | TC-180, TC-182, TC-183 | Tested: 3 PASS |
| NFR-MNT-02 | Numbered migrations | project-report §6.2 | — | TC-178, TC-179, M2 | Partly tested: 2 PASS, 1 NOT TESTED |
| NFR-MNT-03 | Automated tests and CI | project-report §6.2 | — | TC-184, M1 | Partly tested: 1 PASS, 1 NOT TESTED |
| NFR-MNT-04 | One module per business rule (import layering) | project-report §6.2 | — | TC-181 | Tested: 1 PASS |
| NFR-PER-01 | Performance under concurrent use | project-report §6.2 (not stated; added as a gap) | — | TC-188 | **Not tested** (1 case(s) NOT TESTED) |

## 4. Summary

| Coverage | Requirements |
| --- | ---: |
| Tested (all linked cases PASS) | 51 |
| Partly tested | 13 |
| Not tested | 4 |
| No coverage | 1 |
| **Total** | **69** |

"Partly tested" is mostly because a manual API check (M1 to M16) for the same
requirement was not re-run in this cycle, while its automated cases passed.

## 5. Requirements without verified coverage

| Requirement | Description | Gap |
| --- | --- | --- |
| FR-CUS-03 | Shopping cart | Cases exist but none executed |
| NFR-SEC-05 | Parameterised SQL | No test case |
| NFR-USA-01 | Responsive layout for phones | Cases exist but none executed |
| NFR-USA-02 | Light and dark themes | Cases exist but none executed |
| NFR-PER-01 | Performance under concurrent use | Cases exist but none executed |

Other weaknesses not visible in the counts:

- **Frontend behaviour is not tested directly.** Requirements such as
  FR-CUS-08 (track order) and FR-CUS-15 (campus map) are tested at the API
  only. No browser or component tests exist.
- **FR-RID-02 location matching** is not built (TC-126 is NOT TESTED by
  design).
- **FR-CUS-06 real card payments** are tested with simulated PayHere
  notifications only.
- **FR-SYS-01 email** is tested with a local SMTP server, not a real
  provider.
- **NFR-SEC-05 parameterised SQL** has no test; a static check (for example
  searching for string-formatted SQL in `backend/`) or a SQL-injection test
  would close it.
