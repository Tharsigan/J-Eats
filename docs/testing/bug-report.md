# J-Eats bug report

**Version:** `main` at commit `0d34a92`, review date 9 December 2026
**Related:** [execution report](test-execution-report.md), [test cases](test-cases.md)

This log contains **verified issues only**. Sources checked: the test run
of 9 Dec 2026 (490 passed, 0 failed), the repository's documentation, the
GitHub issue tracker (no issues have been opened) and the reported Joe
real-model evaluation in `docs/test-report.md` §4.2. No test failed, so no
product defect was raised by testing in this cycle.

## Fields

| Field | Values |
| --- | --- |
| Severity | Critical (data loss, security breach, system down), High (core feature broken), Medium (feature works with a significant limitation), Low (cosmetic or documentation) |
| Priority | P1 fix now, P2 fix before release, P3 fix when convenient |
| Status | Open, In progress, Fixed, Verified, Closed, Won't fix |

## Summary

| Bug ID | Title | Module | Severity | Priority | Status |
| --- | --- | --- | --- | --- | --- |
| BUG-01 | Test report gives contradictory results | Documentation | Low | P2 | Fixed |
| BUG-02 | README and project report still say 401 tests | Documentation | Low | P3 | Fixed |
| BUG-03 | Documentation index does not list the Joe document | Documentation | Low | P3 | Fixed |
| BUG-04 | Joe p95 latency above the release threshold | 12. AI Assistant (Joe) | Medium | P2 | Open |
| BUG-05 | Project report size table and conclusion predate the Joe update | Documentation | Low | P3 | Open |

---

## BUG-01: Test report gives contradictory results

| Field | Detail |
| --- | --- |
| **Bug ID** | BUG-01 |
| **Bug title** | `docs/test-report.md` gives contradictory results |
| **Module** | Documentation (testing) |
| **Description** | After the Joe update, section 4 was changed to 490 tests, but the header (build `866d8a8`, 29 Nov 2026, "401 automated backend tests") and the conclusion ("all 401 tests pass") were not. Section 6 says the server used "9 migrations" while the repository now has 10. A reader cannot tell which result belongs to which build. |
| **Steps to reproduce** | 1. Open `docs/test-report.md` at `0d34a92`. 2. Compare the header, §4 and §9. |
| **Expected result** | One build, date and test count per result, consistent across the document. |
| **Actual result** | Header and §9 say 401 tests at `866d8a8`; §4 says 490 on 9 Dec 2026. |
| **Severity** | Low |
| **Priority** | P2 (assessment documents must be consistent) |
| **Status** | Fixed |
| **Assigned developer** | Unassigned (fixed in the testing-documentation change) |
| **Resolution notes** | Header and conclusion updated to state both runs and point to `docs/testing/`; the §6 manual checks are labelled as the 29 Nov run with 9 migrations, which was correct for that build. No content removed. |

## BUG-02: README and project report still say 401 tests

| Field | Detail |
| --- | --- |
| **Bug ID** | BUG-02 |
| **Bug title** | `README.md` and `docs/project-report.md` report an outdated test count |
| **Module** | Documentation |
| **Description** | `README.md` (status table, "Tests" row) and `docs/project-report.md` §9 say "401 pytest tests". The suite has 490 since PR #20. |
| **Steps to reproduce** | 1. Open `README.md` and search for "401". 2. Open `docs/project-report.md` §9. |
| **Expected result** | 490, matching the current suite. |
| **Actual result** | 401. |
| **Severity** | Low |
| **Priority** | P3 |
| **Status** | Fixed |
| **Assigned developer** | Unassigned (fixed in the testing-documentation change) |
| **Resolution notes** | Updated to 490 with a link to `docs/testing/`. |

## BUG-03: Documentation index does not list the Joe document

| Field | Detail |
| --- | --- |
| **Bug ID** | BUG-03 |
| **Bug title** | `docs/README.md` does not link `joe-assistant.md` |
| **Module** | Documentation |
| **Description** | `docs/joe-assistant.md` was added in PR #20 but the documentation index was not updated. |
| **Steps to reproduce** | Open `docs/README.md`. |
| **Expected result** | Every document in `docs/` is listed. |
| **Actual result** | `joe-assistant.md` (and now `testing/`) missing. |
| **Severity** | Low |
| **Priority** | P3 |
| **Status** | Fixed |
| **Assigned developer** | Unassigned (fixed in the testing-documentation change) |
| **Resolution notes** | Index now lists `joe-assistant.md` and the `testing/` folder. |

## BUG-04: Joe p95 latency above the release threshold

| Field | Detail |
| --- | --- |
| **Bug ID** | BUG-04 |
| **Bug title** | Joe's 95th-percentile reply time missed the 8 s release threshold |
| **Module** | 12. AI Assistant (Joe), linked case TC-158 |
| **Description** | The real-model evaluation of 9 Dec 2026 (`gemini-3.5-flash-lite`, free-tier key, 56 cases) reported p50 1.9 s and **p95 15.7 s** against a threshold of at most 8 s. Gemini returned "high demand" (503) 11 times during the run and the runner retried, which inflated the slow tail. All quality thresholds were met. |
| **Steps to reproduce** | 1. Set a Gemini API key in `backend/.env`. 2. `cd backend && python evals/run_joe_eval.py`. 3. Read the latency line in `evals/reports/<date>-<model>.md`. |
| **Expected result** | p95 ≤ 8 s. |
| **Actual result** | p95 15.7 s (as reported in `docs/test-report.md` §4.2). |
| **Severity** | Medium (slow answers; no wrong data) |
| **Priority** | P2 (release threshold) |
| **Status** | Open. **Reported, not re-verified in this cycle**: re-running needs a real API key. |
| **Assigned developer** | Unassigned |
| **Resolution notes** | The test report already recommends re-measuring on a paid key before release. If it still misses, look at multi-tool answers first. |

## BUG-05: Project report size table and conclusion predate the Joe update

| Field | Detail |
| --- | --- |
| **Bug ID** | BUG-05 |
| **Bug title** | `docs/project-report.md` §8.3 and §13 describe the system before Joe |
| **Module** | Documentation |
| **Description** | §8.3 still says "Database: 40 tables, 9 migrations" (there are 10 migrations) and gives backend size figures from before PR #20. §13 lists the AI assistant as remaining work, while §10 of the same report marks it "Met (read-only)". The test-count figures in §8.3 and §13 were corrected in this change; the other figures need a developer to re-measure. |
| **Steps to reproduce** | Open `docs/project-report.md`; compare §8.3 and §13 with §10 and `database/migrations/`. |
| **Expected result** | Figures and conclusion match the current system. |
| **Actual result** | Migration count, backend size and the conclusion's remaining-work list are out of date. |
| **Severity** | Low |
| **Priority** | P3 |
| **Status** | Open (test counts fixed; other figures left for the authors) |
| **Assigned developer** | Unassigned |
| **Resolution notes** | Not changed here because the figures need re-measuring and the conclusion is the authors' own wording. |

---

## Observations (not defects)

Kept from `docs/test-report.md` §8 and this audit. They are limitations or
gaps in testing, not failures of built behaviour.

| # | Observation | Source |
| --- | --- | --- |
| OBS-01 | No automated frontend or end-to-end tests | test-report §8, confirmed |
| OBS-02 | Frontend checks (`tsc`, ESLint, build) are not run in CI; only `backend-tests.yml` exists | this audit |
| OBS-03 | PayHere not tried end to end against the live sandbox | test-report §8 |
| OBS-04 | Real email delivery not tested | test-report §8 |
| OBS-05 | Performance not measured; each live stream holds a server thread | test-report §8 |
| OBS-06 | All seeded accounts use `demo123`; change before real use | test-report §8 |
| OBS-07 | If no database is reachable the whole suite is skipped, which can look like a clean local run | this audit (`conftest.py`) |
| OBS-08 | `my-react-app/` is an unused Vite starter in the repository | technical-document §11 |
| OBS-09 | Tamil and Sinhala replies need a native-speaker review | test-report §4.2, joe-assistant §8 |
