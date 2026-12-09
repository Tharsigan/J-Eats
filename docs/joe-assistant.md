# Joe, the J-Eats AI assistant

Joe is a chat assistant inside every signed-in J-Eats workspace (customer,
rider, cafeteria and admin). It answers questions about food on campus, the
user's own orders, wallet and payments, and how J-Eats works, in English and
Tamil, with Sinhala in beta. It uses Google's Gemini API through the
`google-genai` Python SDK.

Joe **reads only**. It cannot place, change or cancel orders, move money or
change settings. For "cancel my order" it checks the J-Eats rules and points
to the existing Cancel button.

- Backend: `backend/assistant/` (the package) and `backend/routes/assistant.py`,
  `backend/routes/admin_ai.py` (thin HTTP layers)
- Frontend: `components/assistant/`, `lib/api/assistant.ts`,
  `lib/stores/assistant.ts`, `components/admin/JoeUsageCard.tsx`
- Database: `database/migrations/010_assistant.sql`
- Tests: `backend/tests/test_assistant_*.py` (Gemini is always faked)
- Real-model evaluation: `backend/evals/run_joe_eval.py`

## 1. Turning Joe on

1. Python 3.11 or newer (the SDK needs it), then
   `pip install -r backend/requirements.txt`.
2. Apply the migration: `python backend/migrate.py`.
3. Put the key in `backend/.env` (gitignored), never in code, the frontend or a
   commit:

   ```
   GEMINI_API_KEY=your-key-from-aistudio.google.com
   ```

4. Frontend: Joe needs the live API. With `NEXT_PUBLIC_USE_MOCKS=false` it is on;
   with mocks on, add `assistant` to `NEXT_PUBLIC_LIVE_FEATURES`.
5. Restart the API. The green "Ask Joe" button appears bottom-right.

Joe is off when any of these is true, and the rest of J-Eats keeps working:
`GEMINI_API_KEY` is empty, `AI_ENABLED=false`, an admin switched it off
(Admin > Reports > "Switch Joe off", no restart needed), or the SDK can't be
imported.

### Settings (`backend/.env`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `GEMINI_API_KEY` | empty | The key. Empty means Joe is off. |
| `AI_ENABLED` | `true` | Server-level switch (needs a restart). |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model id. `gemini-3.8-flash` is the upgrade if quality is weak. |
| `AI_TIMEOUT_SECONDS` | `20` | Budget for one message (all Gemini calls together). |
| `AI_MAX_MESSAGE_CHARS` | `1000` | Longest message a user can send. |
| `AI_HISTORY_EXCHANGES` | `6` | Complete exchanges (question + Joe's reply) sent back as context. |
| `AI_HISTORY_MAX_CHARS` | `8000` | Oldest whole exchanges are dropped above this. |
| `AI_MAX_TOOL_CALLS` | `5` | Tool calls per message; after that Joe must answer. |
| `AI_MAX_OUTPUT_TOKENS` | `800` | Longest reply Gemini may write. |
| `AI_USER_MESSAGES_PER_10MIN` | `20` | Per user. |
| `AI_USER_MESSAGES_PER_DAY` | `150` | Per user, campus day. |
| `AI_DAILY_MESSAGE_CAP` | `3000` | Whole platform, campus day. |
| `AI_DAILY_TOKEN_CAP` | `30000000` | Whole platform, campus day. |
| `AI_RETENTION_DAYS` | `30` | Conversations are deleted this long after their last message. |
| `AI_METRICS_RETENTION_DAYS` | `90` | Usage rows (no text) are kept this long. |
| `AI_NOTICE_VERSION` | `1` | Bump when the privacy notice text changes: everyone sees it again. |
| `AI_PRICE_INPUT_PER_M`, `AI_PRICE_OUTPUT_PER_M` | `0` | US$ per million tokens, for the admin cost estimate. |

`RATE_LIMITS_ENABLED=false` (already used by sign-in limits) also turns Joe's
per-user and platform message limits off, for development.

## 2. How a message is answered

```
browser ── POST /api/ai/conversations/<id>/messages ──> Flask
  1 signed in (require_auth)          7 reserve usage (atomic counters)    429
  2 Joe on?                     503   8 per-user lease (one at a time)     409
  3 privacy notice accepted?    428   9 system prompt + context + history
  4 conversation is mine?       404  10 tool loop with Gemini (max 5 tools)
  5 body valid; known clientMessageId returns the saved answer
  6 redact personal details          11 answer contract (values from MariaDB)
                                     12 save, count tokens, log metrics
```

**Tools.** Gemini never writes SQL. It may only ask for one of these
read-only tools; the server runs them as the signed-in user (identity comes
from the token, never from the model's arguments) and checks every argument
against a strict schema first.

| Tool | Who | What it returns |
| --- | --- | --- |
| `search_help` | everyone | Help text chunks for the user's role (the knowledge base) |
| `search_menu`, `recommend_food`, `get_menu_items` | everyone | Food that can be ordered now; ranked picks; current details by id |
| `list_cafeterias`, `list_dietary_labels`, `get_platform_info` | everyone | Open now, queue and wait; diet labels; fees and settings |
| `get_my_orders`, `get_my_order`, `check_cancellation` | customers | Their own orders only (`customer_id = me`) |
| `get_my_wallet`, `get_payment_status` | customers, riders | Their own wallet and payments only |
| `get_my_preferences` | customers | Saved dietary labels |
| `get_my_active_job`, `get_my_earnings` | riders | Their own job and earnings |
| `get_my_kitchen_summary` | cafeteria staff | Their own cafeteria's orders, queue and low stock |

Admins get the public tools only. Another user's order id answers "not found",
and the reply never confirms it exists.

**Answer contract: Gemini picks ids, J-Eats supplies every value.** Gemini must
finish by calling `answer(reply, refs, follow_ups, language)`:

- `refs` are kept only if a tool returned that id in this request, or the
  conversation showed it before. Anything else is dropped (`invented_ref`).
- Every kept ref is read again from MariaDB with its owner rule, and the
  cards (food, order, cafeteria, wallet, payment) are built from those rows.
  A sold-out item shows sold out whatever Gemini wrote.
- The reply text writes values as placeholders, which the server fills:
  `{{price:ITEM}}`, `{{name:ITEM}}`, `{{status:ORDER}}`, `{{total:ORDER}}`,
  `{{balance}}`, `{{wait:VENDOR}}`, `{{fee:delivery_fee}}`. A placeholder that
  can't be filled takes its sentence with it.
- Backstop: a sentence that still writes a money amount the user didn't type,
  or an order status next to an order id, is removed (`raw_value`).
- Action buttons come from a server allow-list of app paths; Gemini can't add
  links. The frontend renders replies as plain text (no HTML).

**Recommendations** are decided in Python (`assistant/recommend.py`), not by
Gemini: hard filters (in stock, cafeteria open, ordering open, the customer's
saved dietary labels unless they say otherwise), budget (plus the delivery fee
for delivery), category or "spicy" (matched in descriptions only), a fixed
ranking (`WEIGHTS`), and relaxing one constraint at a time (category,
cafeteria, then budget +20%; never a dietary label), reported in the result.

**Knowledge base** (`backend/assistant/knowledge/*.md`, 14 files): written from
the code. Each file's front matter lists the `source_files` it describes;
a test fails if one is deleted, and another fails if an order status in
`06-order-tracking.md` disappears from `order_flow.STATUSES`. When you change
a feature, update its knowledge file in the same pull request. Search is BM25
in pure Python, built at startup; queries are written in English, which also
covers Tamil and Sinhala questions.

## 3. Conversations

- Many conversations per user (Recent chats menu, last 20). Ids are random,
  and every query also filters by `user_id`: someone else's conversation answers
  404, like a missing one. Admins have no endpoint to read anyone's chats.
- One Joe request at a time per user, across tabs and devices (a lease row in
  `ai_user_state`); another tab gets 409 "Joe is answering in another window".
- Each message carries a `clientMessageId` (UUID). Sending the same id again
  returns the saved answer without calling Gemini (double clicks, retries).
  After a failure, Retry resends the same id.
- History: the last 6 complete exchanges, at most 8,000 characters. Tool
  results are never stored; Joe's message keeps only the ids it showed, so
  "which one is cheapest?" makes Gemini look the prices up again.

## 4. Privacy

- Before the first message the panel shows a notice (Gemini is Google's
  service; don't type personal details; 30-day retention; Joe can make
  mistakes) with "I understand". Acceptance is stored with its version.
- Sent to Gemini: the user's role, local time, current page path, the
  redacted message and the tool results Joe asked for. **Never** the name,
  email, phone, campus or NIC number, user id, password hash or token.
- Before storing or sending, `assistant/redact.py` replaces emails, Sri Lankan
  phone numbers, NIC numbers and card-like numbers (Luhn check) with
  `[removed]`, and the reply says so.
- Tool results are trimmed (`redact.py`): no handover codes, pickup tokens,
  delivery destinations, notes, other people's names or gateway references.
- Logs hold ids, role, tool names, token counts, latency, status and error
  codes, never message text. Exceptions are logged by type only. The SDK's and
  HTTP client's loggers are set to WARNING. A test checks a marker string
  never reaches a log record.
- Retention: conversations are deleted 30 days after their last message, and
  users can delete one or all at any time (hard delete, messages and feedback
  with it). `ai_requests` (no text) is kept 90 days. The cleanup runs in the
  background job pass, which holds a database lock, so with several workers or
  servers only one runs it. Database backups keep deleted rows until the
  backup expires.
- On Google's side: the free tier lets Google use prompts to improve its
  products; the paid tier does not. Use a paid key in production and read the
  current Gemini API terms for how long Google keeps prompts for abuse
  monitoring.

## 5. API

| Method and path | Who | Notes |
| --- | --- | --- |
| `GET /api/ai/status` | anyone | `{enabled, languages, betaLanguages, noticeVersion, maxMessageChars}`, plus `noticeAccepted` when signed in |
| `POST /api/ai/privacy/accept` | signed in | `{noticeVersion}` |
| `GET /api/ai/conversations` | signed in | my last 20 |
| `POST /api/ai/conversations` | signed in, notice accepted | `201 {id}` |
| `GET /api/ai/conversations/<id>` | owner | messages, with cards rebuilt from the database now |
| `DELETE /api/ai/conversations/<id>` | owner | hard delete |
| `DELETE /api/ai/conversations` | signed in | delete all of mine: `{ok, deleted}` |
| `POST /api/ai/conversations/<id>/messages` | owner, notice accepted | `{message, clientMessageId, page?}` → `{messageId, reply, language, cards, actions, suggestions, sources, redacted, status}` |
| `GET /api/ai/suggestions` | signed in | starter questions for my role |
| `POST /api/ai/messages/<id>/feedback` | owner | `{rating: "up"\|"down", comment?}` |
| `GET /api/admin/ai/usage` | admin | `?range=today\|week\|month` usage, errors, latency, tools, feedback, cost estimate, today's caps |
| `PATCH /api/admin/ai/settings` | admin | `{enabled}`: the kill switch, logged in system logs |

Errors are `{"error", "code"}`: 400 bad input, 404 not found, 409 busy,
428 `privacy_notice_required`, 429 limits (with `Retry-After`), 503 Joe off
or Gemini failing ("Your orders and wallet are not affected"). A Gemini safety
block answers 200 with a polite refusal. No Gemini error text or key ever
reaches the browser.

## 6. Limits, cost and monitoring

- Limits are counters claimed with one conditional `UPDATE ... WHERE requests
  < limit`, so they are exact across threads, workers and servers. A message
  that fails because of Gemini is given back.
- After 5 Gemini failures within a minute, a worker pauses Joe for 60 seconds
  (503) instead of hammering Google. A busy-model 503 is retried once.
- Admins get in-app alerts (and email if they chose it) at 80% and 100% of a
  daily cap, and when more than 20% of the last 50 requests failed.
- Admin > Reports shows messages, people, failures, p50/p95 response time,
  tokens, a cost estimate (set `AI_PRICE_*`), tool use and feedback.
- Rough cost: a message uses about 4,000 to 6,000 tokens (instructions, tool
  declarations, tool results and history). Check current prices on Google's
  pricing page and set the caps to match your budget.

## 7. Testing

`pytest` covers every scenario with a scripted fake Gemini
(`fake_gemini` in `tests/conftest.py`); an autouse fixture makes any
unscripted call fail, so tests never reach Google even with a real key in
`.env`. Files: `test_assistant_chat.py` (flow, answer contract, history,
failures, privacy, logs), `test_assistant_access.py` (auth, other users'
data, roles, injection, switches, limits, concurrency, feedback, admin),
`test_assistant_data.py` (recommendations, availability, payments,
redaction, deletion, retention, knowledge base), plus the contract test and
`test_import_layers.py`.

The real-model evaluation is run by hand, before a release or a model change:

```
cd backend
python evals/run_joe_eval.py               # all cases in evals/cases.json
python evals/run_joe_eval.py --only tamil,sinhala --delay 8
```

It builds a throwaway database (`j_eats_eval`), marks one item sold out and
one cafeteria closed, sends each case through the real routes with the real
key, checks the results in code (no AI judge) and writes
`evals/reports/<date>-<model>.md` (gitignored). On a free-tier key use
`--delay 8` or more: the free tier allows about 15 Gemini calls a minute and a
message takes 2 or 3.

## 8. Known limits

- Joe reads only; there are no write actions (a confirm-before-acting flow is
  future work).
- There is no nutrition data, so Joe gives no calorie or protein figures for
  menu items. There is no live rider location.
- The panel's own labels are English; Joe answers in the user's language.
  Order status words inside a Tamil or Sinhala reply are filled in English.
- Sinhala is beta until native speakers review it (average 4 of 5 or better).
- Keyword search can miss questions phrased very differently from the help
  text; Gemini embeddings are the next step if the evaluation shows misses.
