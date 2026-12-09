# Test evidence

Raw output from each execution cycle, so that every PASS in
[test-cases.md](../test-cases.md) and
[test-execution-report.md](../test-execution-report.md) can be checked.

## Layout

One folder per execution cycle, named by date (`YYYY-MM-DD`):

```
test-evidence/
├── README.md
└── 2026-12-09/                commit 0d34a92
    ├── pytest-report.xml      JUnit XML from pytest: every test case, time and result
    ├── pytest-output.log      console output of the same run (490 passed)
    └── frontend-checks.log    output of tsc --noEmit, npm run lint and npm run build
```

## 2026-12-09 cycle

| File | Produced by | Shows |
| --- | --- | --- |
| `pytest-report.xml` | `python -m pytest -q -rs --junitxml=pytest-report.xml` in `backend/` | `tests="490" failures="0" errors="0" skipped="0"`; per-test results used to set PASS in test-cases.md |
| `pytest-output.log` | same command | summary line `490 passed in 202.77s` |
| `frontend-checks.log` | `npx tsc --noEmit`, `npm run lint`, `npm run build` | all three exit 0; the build's route list |

The database password is not recorded. Environment details are in the
execution report, section 1.

The same commit also passed the `Backend tests` GitHub Actions workflow
(push to `main`, 9 Dec 2026). Each CI run uploads its own
`pytest-report` artifact, which can be downloaded from the run page under
the repository's **Actions** tab.

## Adding evidence for a new cycle

1. Create a folder named with the date.
2. Run the backend suite with `--junitxml=<folder>/pytest-report.xml` and
   save the console output.
3. Save the frontend check output.
4. For manual cases (M1 to M16, TC-185 to TC-189), save `curl` output or
   screenshots named by test case ID, for example `M8-place-order.txt` or
   `TC-185-phone-layout.png`.
5. Never save passwords, tokens, API keys or real personal data. Redact
   them before committing.

Older screenshots of the app in demo mode (29 Nov 2026) are in
`docs/images/`.
