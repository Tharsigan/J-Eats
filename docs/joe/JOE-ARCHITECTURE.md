# Joe 2.0 architecture

Joe 2.0 builds on Joe 1 (`backend/assistant/`, docs/joe-assistant.md). Nothing
that worked was replaced: the answer contract, redaction, limits, lease,
conversations, the kill switch and the usage dashboard all stay. Joe 2.0 adds
four things around them:

1. a **deterministic router** that answers common questions without Gemini,
   and keeps Joe useful when Gemini is down or out of quota;
2. a **free-tier guard** that meters Gemini *calls* (not messages) per minute
   and per Pacific day, with a fallback model and backoff;
3. **bridge tools** that read through the existing authorised API routes, so
   Joe sees exactly what the user's own screens see, and no more;
4. **confirmed actions**: Joe prepares an action, the user confirms it on a
   card, and the server runs the existing API route as that user and verifies
   the result in the database before Joe says it happened.

```
browser (Joe widget)                       Flask
 ├─ POST /ai/conversations/<id>/messages ─> service.send_message
 │     {message, page, context:{cart}}        1 auth, notice, ownership, redaction, limits, lease (Joe 1)
 │                                            2 router.route()  ── match? ─> tools.run() ─> template reply (0 Gemini calls)
 │                                            3 else quota.claim() ─> Gemini tool loop (Joe 1) with role tools
 │                                               └ Gemini error / quota out ─> router fallback, else 503
 │                                            4 answer contract: values and cards from MariaDB
 ├─ PATCH /ai/actions/<id>  {changes}  ───> actions.update(): deterministic re-quote (0 Gemini calls)
 ├─ POST  /ai/actions/<id>/confirm  ──────> actions.confirm(): one-shot claim, bridge.call(existing route,
 │                                            user's own token), verify in DB, audit, Joe message
 └─ POST  /ai/actions/<id>/cancel
```

## 1. Modules

| Module | New? | Job |
| --- | --- | --- |
| `assistant/service.py` | changed | request pipeline; router first, Gemini second, router fallback |
| `assistant/router.py` | new | intent rules (English and Tamil keywords), template replies |
| `assistant/quota.py` | new | Gemini call meter (RPM, RPD), cooldown after 429 |
| `assistant/bridge.py` | new | calls an existing Flask route in-process as the signed-in user |
| `assistant/actions.py` | new | proposals, quotes, confirm, verify, audit (`ai_actions`) |
| `assistant/tools.py` | changed | role tool sets: customer, rider, cafeteria, admin, action tools |
| `assistant/answer.py` | changed | new card kinds (`action`, `stats`, `job`, `kitchen_order`), `{{stat:key}}` placeholders |
| `assistant/context.py` | new | page kinds, page-aware suggestions, cart context, history summary |
| `assistant/cache.py` | new | short-lived cache for knowledge-only answers |
| `assistant/gemini_client.py` | changed | fallback model, 429 backoff |
| `assistant/settings.py` | new | Joe 2.0 settings with env defaults (kept out of `config.py`, which PR 77 edits) |
| `components/assistant/*` | changed/new | animated Joe, states, action and stats cards, page hints |

## 2. Request pipeline

Joe 1's twelve steps stay. Joe 2.0 inserts the router after the lease:

1. `router.route(user, text, page, cart)` returns a plan (tools to run and a
   template) only for clear, single-intent messages: greetings, "track my
   order", "my orders", "wallet balance", "available jobs", "my earnings",
   "today's summary" (cafeteria), "how many orders today" (admin), "food under
   Rs. 400", "what's in my cart". Anything with a second clause, a question
   about rules, or words the router doesn't know goes to Gemini.
2. The plan's tools run through the same `tools.run()` (same role checks), and
   the reply is a template in the user's language (English or Tamil, from the
   script of the message). Cards come from the answer contract as usual.
3. Otherwise `quota.claim()` reserves one Gemini call for each model turn; if
   the minute or day budget is spent, the router's **fallback** runs (a wider
   rule set), and if nothing matches, Joe says it is busy and lists what it can
   still do (chips), status 200, not an error.
4. Gemini errors (429, 5xx, timeout) also fall back to the router before
   giving the 503 of Joe 1.

## 3. Tools

All tools run as the signed-in user; identity never comes from the model.
`bridge.call()` invokes an existing route with the user's own bearer token, so
the route's own `@require_role` and ownership checks apply. Results are
trimmed (`redact.py`) before Gemini sees them.

See JOE-CAPABILITIES.md for the full list per role.

## 4. Confirmed actions

- `prepare_*` tools never change anything. They validate (deterministically),
  price the request from the database and store an `ai_actions` row
  (`proposed`, expires after 10 minutes) owned by the user and conversation.
- The answer shows it as an **action card**. Order cards are editable
  (quantity, pickup/delivery, slot, payment, drop-off); each edit is a
  `PATCH` that re-quotes in Python with no Gemini call.
- `POST /ai/actions/<id>/confirm` atomically moves `proposed → running`
  (one conditional `UPDATE`, so a double click or a second tab cannot run it
  twice), then calls the **existing route** (`POST /api/orders`, `POST
  /api/orders/<id>/complaints`, `POST /api/courier/jobs/<id>/accept`, `POST
  /api/cafeteria/orders/<id>/status`, ...). Its answer decides the outcome: a
  refusal is shown in the route's own words. On success the result is read back
  from MariaDB with the owner rule (for an order: `customer_id = me`, created
  by this action) and only then marked `succeeded` with the real order id and
  status.
- Adding to the cart is a browser action (the cart lives in the browser):
  confirm returns server-priced lines and the widget adds them to the cart
  store, which applies its own one-cafeteria rule.
- Every proposal, confirm, failure and cancel is logged in `system_logs`
  (`log_event`) and kept on the `ai_actions` row (audit trail).
- Gemini cannot confirm anything: there is no confirm tool. Only a click.

## 5. Knowledge (RAG)

- Runtime knowledge stays as small role-tagged markdown files in
  `backend/assistant/knowledge/`, searched with BM25 (no embeddings: the
  corpus is ~30 KB and BM25 has no API cost or extra service). Joe 2.0
  refreshes the stale files and adds complaints, dashboards for each role, and
  "what Joe can do".
- Each file lists its `source_files`. `python evals/knowledge_freshness.py`
  lists files whose sources changed in git after `last_verified`, so a
  feature change shows which help text to update. The tests keep checking that
  every listed source exists and that order statuses match `order_flow`.
- Tamil and Sinhala questions: Gemini writes English search words (Joe 1);
  the router has a small Tamil keyword table for its intents.

## 6. Free tier

| Measure | Where |
| --- | --- |
| Router answers common questions with 0 Gemini calls | `router.py` |
| Gemini calls metered per minute and per Pacific day (`AI_GEMINI_RPM`, `AI_GEMINI_RPD`) | `quota.py` |
| After a 429, a cooldown (`AI_GEMINI_COOLDOWN_SECONDS`) and the optional `GEMINI_FALLBACK_MODEL` | `gemini_client.py`, `quota.py` |
| One retry with backoff on 5xx, none on 4xx | `gemini_client.py` |
| Knowledge-only answers cached per role and language (`AI_CACHE_SECONDS`) | `cache.py` |
| Order editing, quotes, validation, totals, stats: Python and SQL only | `actions.py`, `analytics.py` |
| History: last 6 exchanges plus a deterministic one-line summary of older ones | `context.py` |
| Tool declarations sent are only the role's own | `tools.py` |
| Model, limits and timeouts from environment variables | `settings.py`, `config.py` |

## 7. Security

- Backend role checks twice: the tool set per role, then the route's own
  decorator through the bridge.
- Ownership: every read filters by the user; another user's ids answer "not
  found".
- Actions: owner + conversation check, expiry, one-shot claim, re-validation by
  the real route, verification in the database, audit log.
- Prompt injection: tool results and user text are data; Gemini can only call
  declared tools with schema-checked arguments; links come from an allow-list;
  values come from the database.
- No SQL from the model, no code execution, no keys in the browser, redaction
  of personal numbers, logs without message text.

## 8. Frontend

The Joe widget is the only new UI. Existing pages, layouts, colours and
navigation are unchanged. The widget adds an animated Joe (SVG, with idle,
greeting, thinking, responding, success and error states), a welcome screen,
page-aware hints, and cards for food, orders, action drafts, stats and jobs.
All buttons do real things: navigate to an allow-listed page, edit a draft,
confirm or cancel an action, or send a suggested question.
