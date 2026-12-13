# Joe 2.0 implementation roadmap

Each phase is one commit on the Joe 2.0 branch, with its tests passing before
the next starts. Existing behaviour is kept unless a phase says otherwise.

**Status (14 Dec 2026): all seven phases are built.** Follow-ups that are not
part of this work: a drawn Joe character to replace the SVG one, Sinhala
review by native speakers, wallet top-ups and order cancellation through Joe
(they wait for the counter top-up routes and PR 77's cancellation rules), and
a real-key evaluation run of the new intents with `evals/run_joe_eval.py`.

| Phase | Scope | Files |
| --- | --- | --- |
| 1 | Audit and documents | `docs/joe/*` |
| 2 | Settings module, Gemini call meter, fallback model and backoff, bridge to existing routes, deterministic router with English and Tamil intents, router fallback when Gemini fails | `assistant/settings.py`, `quota.py`, `bridge.py`, `router.py`, `service.py`, `gemini_client.py` |
| 3 | Role tools for riders, cafeterias and admins; refreshed knowledge files plus new ones; knowledge freshness report | `assistant/tools.py`, `assistant/knowledge/*`, `evals/knowledge_freshness.py` |
| 4 | Confirmed actions: `ai_actions` table (migration 032), prepare tools, editable order drafts, confirm through the existing routes, verification and audit; new API routes | `database/migrations/032_assistant_actions.sql`, `assistant/actions.py`, `routes/assistant.py` |
| 5 | Stats placeholders and cards, page context (cart, page kind), page-aware suggestions, history summary, answer cache | `assistant/answer.py`, `context.py`, `cache.py` |
| 6 | Joe widget: animated SVG Joe, states, welcome, page hints, action/stats/job cards, confirm dialog, cart hand-off | `components/assistant/*`, `lib/api/assistant.ts`, `lib/stores/assistant.ts`, `lib/types.ts` |
| 7 | Tests for every role, actions, permissions, cross-user, quota, Tamil; docs update; full suite | `backend/tests/test_joe2_*.py`, `docs/joe-assistant.md` |

## Database changes

Only one new table, `ai_actions` (migration 032; PR 77 uses 031). It stores a
proposed action, its owner and conversation, its validated payload, the
quote shown, status, the result and timestamps. Nothing else in the schema
changes. Joe 2.0's counters reuse `ai_usage_counters`.

## Configuration (all optional)

| Variable | Default | Meaning |
| --- | --- | --- |
| `GEMINI_FALLBACK_MODEL` | empty | Tried once when the main model answers 429 or 404 |
| `AI_GEMINI_RPM` | `10` | Gemini calls per minute for the whole platform (free tier Flash-Lite ≈ 15) |
| `AI_GEMINI_RPD` | `900` | Gemini calls per Pacific day (the free-tier daily cap is set per project in AI Studio) |
| `AI_GEMINI_COOLDOWN_SECONDS` | `30` | Pause after Google answers 429 |
| `AI_ROUTER_ENABLED` | `true` | Answer common questions without Gemini |
| `AI_CACHE_SECONDS` | `600` | Cache for knowledge-only answers (0 turns it off) |
| `AI_ACTION_TTL_MINUTES` | `10` | How long an unconfirmed action stays valid |

## Risks and decisions

- **PR 77** edits `routes/orders.py`, `order_flow.py`, `config.py` and the
  cancellation rules. Joe 2.0 does not edit those files: actions call the
  routes as they are, so after PR 77 merges Joe follows the new rules without
  code changes. Only the refunds help text needs its update then.
- **Slot capacity** is advisory in the app (`/slots` shows full, checkout does
  not refuse). Joe shows the same hint and does not enforce a rule the app
  doesn't have.
- **Character art**: no Joe image exists in the repository or the project
  folder, so the widget ships an SVG Joe; replacing it is one component
  (`JoeAvatar.tsx`).
- **Card payments**: when `PAYMENT_GATEWAY=payhere`, a confirmed order answers
  with the PayHere checkout, and the widget sends the user there, as checkout
  does.

## Testing strategy

- Backend: pytest against a disposable MariaDB with a scripted fake Gemini
  (no network). Joe 2.0 tests cover each role's tools, router intents in
  English and Tamil, quota exhaustion and Gemini failures falling back,
  action proposals, edits, confirm success, refusals by the real route,
  double confirm, expiry, another user's action, role and cross-user
  protection, injection attempts and stats placeholders.
- The full existing suite runs before the PR.
- Frontend: TypeScript, ESLint and a production build.
- Real model: `backend/evals/run_joe_eval.py` by hand with a free-tier key
  (`--delay 8`).
