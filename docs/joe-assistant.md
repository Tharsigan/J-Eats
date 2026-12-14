# Joe, the J-Eats AI assistant

Joe is a chat assistant inside every signed-in J-Eats workspace (customer,
rider, cafeteria and admin). It answers questions about food on campus, the
user's own orders, wallet and payments, and how J-Eats works, in English and
Tamil, with Sinhala in beta. It uses Google's Gemini API through the
`google-genai` Python SDK.

**Joe 2.0** knows the user's role and the page they have open, and can do a
small set of things for them, always with the user's own confirmation:

- customers: place an order, add food to the cart, report a problem with an order;
- riders: accept, decline, hand back or pick up a delivery job;
- cafeteria staff: move one of their orders to its next kitchen step.

Joe only *prepares* an action: the panel shows a card with the server's prices
and checks, the user can change it, and nothing happens until they press
Confirm. Confirm runs the normal J-Eats route as the user (the same validation
as the app's own buttons) and the result is checked in the database before Joe
says it worked. Joe still cannot cancel orders, move money or change
settings. For "cancel my order" it checks the rules and points to the
existing Cancel button.

Joe 2.0 is built to run on the **Gemini free tier**: a deterministic router
answers common questions (balance, orders, jobs, kitchen, sales, stats) with no
AI call, Gemini calls are metered per minute and per day, and when Gemini is
rate-limited or down Joe answers in *basic mode* from J-Eats data instead of
failing. The design is in `docs/joe/` (`JOE-ARCHITECTURE.md`,
`JOE-CAPABILITIES.md`, `JOE-IMPLEMENTATION-ROADMAP.md`, and the app audit in
`J-EATS-KNOWLEDGE-BASE.md`).

- Backend: `backend/assistant/` (the package) and `backend/routes/assistant.py`,
  `backend/routes/admin_ai.py` (thin HTTP layers)
- Frontend: `components/assistant/`, `lib/api/assistant.ts`,
  `lib/stores/assistant.ts`, `components/admin/JoeUsageCard.tsx`
- Database: `database/migrations/010_assistant.sql`, `032_assistant_actions.sql` (Joe 2.0 actions)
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

Joe 2.0 settings (read by `backend/assistant/settings.py`, also from `backend/.env`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `GEMINI_FALLBACK_MODEL` | empty | Tried once when the main model answers 429 or 404 (for example `gemini-3.5-flash-lite` behind a Flash main model). |
| `AI_GEMINI_RPM` | `10` | Gemini calls a minute, all users. Keep it under your key's free-tier limit. |
| `AI_GEMINI_RPD` | `900` | Gemini calls a day (the free tier resets at midnight Pacific time). |
| `AI_GEMINI_COOLDOWN_SECONDS` | `30` | After a 429 from Google, no Gemini calls for this long (basic mode meanwhile). |
| `AI_ROUTER_ENABLED` | `true` | Answer common questions without Gemini, and fall back to basic mode. `false` behaves like Joe 1 (503 when Gemini fails). |
| `AI_CACHE_SECONDS` | `600` | How long a general help answer (no personal data) is reused. `0` turns the cache off. |
| `AI_ACTION_TTL_MINUTES` | `10` | How long a prepared action can be confirmed. |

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

**Before Gemini (Joe 2.0).** `assistant/router.py` matches short English and
Tamil questions it is sure about ("my wallet balance", "my orders", "available
jobs", "today's sales", "platform stats") to a tool and a fixed template, so
they cost no Gemini call. A first message that is a general help question is
answered from the cache when the same question was asked recently. Everything
else goes to Gemini, through the call meter (`assistant/quota.py`). When the
meter is full, Google answers 429, or Gemini fails, the message gets a basic
mode answer from the router instead of an error. The reply's `mode` says
which path answered (`gemini`, `router`, `cache`, `fallback:<reason>`).

**Tools.** Gemini never writes SQL. It may only ask for one of these
tools; the server runs them as the signed-in user (identity comes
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

Joe 2.0 adds role tools (`assistant/role_tools.py`), each limited to the
user's own data:

| Tool | Who | What it returns |
| --- | --- | --- |
| `get_cart`, `get_delivery_options`, `get_my_complaints` | customers | The cart the widget sent (ids and quantities, priced from the database); slots, fee and drop-off points; their reports |
| `get_available_jobs`, `get_my_deliveries`, `get_delivery_history` | riders | Open jobs they can take; what they carry now; past deliveries |
| `get_incoming_orders`, `get_kitchen_order`, `get_sales_summary`, `get_menu_status` | cafeteria staff | Their own cafeteria only |
| `get_platform_stats`, `get_operations_now`, `get_delivery_stats`, `get_operational_issues`, `get_user_activity` | admins | Aggregates from the existing analytics code (no raw SQL, no personal details) |
| `prepare_order`, `prepare_add_to_cart`, `prepare_complaint` | customers | Store a proposal and return it as a card. Never acts. |
| `prepare_job_action` | riders | Same, for accept, decline, release or pickup |
| `prepare_order_step` | cafeteria staff | Same, for the order's next kitchen step |

Another user's order id answers "not found", and the reply never confirms it
exists.

**Confirmed actions** (`assistant/actions.py`, table `ai_actions`). A prepare
tool validates the request with the same rules as checkout (ordering open,
one cafeteria per cart, live-order limit, cafeteria open, slot list and lead
time, cash cutoff, wallet balance, card gateway, delivery destination) and
stores a quote. The card shows the quote; edits (`PATCH`) re-quote it with no
Gemini call. Confirm:

1. re-quotes (prices and stock may have changed) and refuses if anything is now wrong;
2. moves the action from `proposed` to `running` with one conditional `UPDATE`,
   so a double click or a second tab can't run it twice;
3. calls the existing route as the user (`assistant/bridge.py`: an in-process
   request with the user's own token to an allow-list of routes, so ownership,
   roles and validation are exactly the app's);
4. checks the result in the database (for an order: a new order of this user
   since the confirm) and only then marks it `succeeded`;
5. writes a system log entry and adds the outcome to the conversation.

An action expires after `AI_ACTION_TTL_MINUTES`. Gemini is told that a
prepared action is not done, and the answer contract shows the action card
whatever the reply text says.

**Page awareness.** The widget sends the path of the open page; the server
maps it to a page kind from an allow-list for the user's role (other paths are
ignored) and adds one line to Gemini's context. `GET /api/ai/hint` gives the
greeting and chips for that page with no AI call. Nothing from the page itself
is sent, only the path and, for customers, the cart as item ids and
quantities.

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

**Knowledge base** (`backend/assistant/knowledge/*.md`, 19 files): written from
the code. Each file's front matter lists the `source_files` it describes;
a test fails if one is deleted, and another fails if an order status in
`06-order-tracking.md` disappears from `order_flow.STATUSES`. When you change
a feature, update its knowledge file in the same pull request, and set its
`last_verified` date. `python backend/evals/knowledge_freshness.py` lists the
files whose source files changed after they were last verified. Search is BM25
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
| `POST /api/ai/conversations/<id>/messages` | owner, notice accepted | `{message, clientMessageId, page?, context?: {cart: [{itemId, quantity}]}}` → `{messageId, reply, language, cards, actions, suggestions, sources, redacted, status, mode}` |
| `GET /api/ai/hint` | signed in | `?page=&cart=` the page-aware greeting and chips (no Gemini call) |
| `GET /api/ai/actions/<id>` | owner | the action card now |
| `PATCH /api/ai/actions/<id>` | owner, Joe on | change a proposed action; returns the card re-quoted |
| `POST /api/ai/actions/<id>/confirm` | owner, Joe on | the user's confirmation; returns the card with the verified result (a repeat returns the recorded outcome) |
| `POST /api/ai/actions/<id>/cancel` | owner | cancel a proposed action |
| `GET /api/ai/suggestions` | signed in | starter questions for my role |
| `POST /api/ai/messages/<id>/feedback` | owner | `{rating: "up"\|"down", comment?}` |
| `POST /api/ai/transcribe` | signed in, notice accepted, Joe on | multipart `audio` (≤ `AI_VOICE_MAX_BYTES`), `language` (`auto`\|`en`\|`ta`), `durationMs` → `{text, language: "en"\|"ta"\|"mixed", requestedLanguage, provider, ms}`. Never sends a chat message |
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
- Joe 2.0 also meters Gemini calls themselves (`AI_GEMINI_RPM`, `AI_GEMINI_RPD`)
  and pauses Gemini for `AI_GEMINI_COOLDOWN_SECONDS` after a 429; the router
  answers in basic mode meanwhile. A 5xx is retried once and a 429 or 404 tries
  `GEMINI_FALLBACK_MODEL` once.
- Admin > Reports shows Gemini calls against the free-tier limits, answers by
  mode (Gemini, without AI, basic mode), action outcomes, messages, people, failures, p50/p95 response time,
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
`test_joe2_agent.py` (router, Tamil, role tools, cross-role refusals, quota and
basic mode, cache, page hints), `test_joe2_actions.py` (prepare, edit,
confirm, double confirm, expiry, other users' actions, verification, every
action kind),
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

## 8. Joe the mascot

`components/assistant/JoeMascot.tsx` is the only way Joe is drawn, so he looks
the same everywhere (chat button, chat header, welcome screen, typing
indicator, and the customer Home page card `JoeHomeCard.tsx`).

- **Art.** `public/images/joe/joe-full.webp` (whole character, 720 px wide,
  about 65 KB) and `joe-head.webp` (head and hat, 256 px, about 15 KB), cut out
  of the approved mascot image with the face removed from the visor.
  `next/image` serves them at the size each place needs.
- **Face.** The glowing cyan eyes and mouth are SVG drawn over the visor, so
  expressions change without new images. `VISOR` in the component holds where
  the visor is in each image; update it if the art is replaced.
- **States.** `idle`, `welcome`, `thinking`, `talking`, `happy`,
  `celebrating`, `recommending`, `confused`, `error` (type `JoeState` in
  `lib/types.ts`). The chat picks one from what is happening: thinking while
  waiting, talking after an answer, recommending when the answer has food
  cards, confused after a refusal, celebrating after an order is placed, happy
  after another confirmed action, error on a failure, welcome on a new chat.
- **Motion.** CSS transforms and opacity only, no animation library and no
  JavaScript timers per frame; everything stops under `prefers-reduced-motion`.
- Use `<JoeMascot state="..." variant="head|full" size={px} />`, with
  `decorative` when visible text already names Joe.

## 9. Voice input

The mic in Joe's message box turns speech into text. **It never sends anything:**
the words are added after whatever is already typed, and the person reads,
edits and presses Send as usual. A failure leaves the typed text alone.

**In the browser** (`components/assistant/JoeVoiceInput.tsx`, helpers in
`lib/voice.ts`): press the mic, the browser asks for the microphone once, a red
dot, a live waveform (still bars with reduced motion) and a `0:07 / 1:00` timer
show while recording. Stop (or the mic again) uploads; Cancel or Escape throws
the recording away. At the time limit it stops by itself and uses what was said.
While Google works, Joe's thinking face and a progress bar show, with Cancel.
Errors say what to do (microphone blocked, no microphone, nothing heard, too
long, busy, offline) and Retry re-sends the same recording when that can help,
so the person does not have to speak again. A language choice (Auto, English,
தமிழ்) sits in the recording bar and is remembered in `localStorage`. Chrome,
Edge and Firefox record WebM/Opus; Safari records MP4/AAC; 32 kbit/s mono, so a
minute is about 240 KB. The mic is hidden when the browser has no
`MediaRecorder`, the page is not HTTPS, or `voice.enabled` is false in
`/api/ai/status`.

**On the server** (`backend/assistant/transcribe.py`, route in
`routes/assistant.py`):

1. Signed in, privacy notice accepted, Joe on, voice on (`AI_VOICE_ENABLED`).
2. Checks before Google: the request size, the file type (by its first bytes,
   not just the name), not empty, at least 0.4 s, at most `AI_VOICE_MAX_SECONDS`
   (+2 s slack) and `AI_VOICE_MAX_BYTES`, a known language.
3. Per-person limits (`AI_VOICE_PER_10MIN`, `AI_VOICE_PER_DAY`, 429 `voice_limit`)
   and the shared Gemini meter and cooldown (429 `voice_quota`), like chat.
4. The audio is read into memory, sent once inline to Google with the same
   `GEMINI_API_KEY` and is never written to disk or the database; the upload
   is closed when the request ends. Only the usual Gemini metrics are kept.
5. Providers, chosen per language:
   - `transcribe`: `AI_TRANSCRIBE_MODEL` (default `gemini-transcribe-1`) through
     the Interactions API with `transcription_config` (verbatim mode, language
     codes `en-IN,en-US` for English, none for Auto so it detects and follows
     code-switching) and J-Eats words, canteen and menu names as custom vocabulary.
   - `gemini`: `GEMINI_MODEL` with the audio and a "write exactly what is said,
     keep each language in its own script, never translate" prompt.
   English and Auto use `AI_TRANSCRIBE_PROVIDER`; Tamil uses
   `AI_TRANSCRIBE_TAMIL_PROVIDER` (default `transcribe`). Tamil is **not** on
   gemini-transcribe-1's published language list (checked 14 Dec 2026), so it
   has its own switch; the real-audio check below picked `transcribe`. With
   `AI_TRANSCRIBE_FALLBACK` the other provider is tried once if the first fails
   or hears nothing (not after a 429 or a bad key: same key, same quota).
6. The answer is the text as spoken, never translated; `language` says `en`,
   `ta` or `mixed`. The transcription model and the Interactions API need
   Google's `v1beta` API (the SDK default `v1` answers 404); `_client(beta=True)`
   sets that.

Errors: 400 `empty_audio`/`audio_too_short`/`bad_language`, 413
`audio_too_large`/`audio_too_long`, 415 `unsupported_audio`, 422 `no_speech`,
429 `voice_limit`/`voice_quota` (with `Retry-After`), 503 `voice_off`/
`voice_timeout`/`voice_failed`.

**Checking real accuracy.** The tests use a fake Gemini. To measure the real
models, run on a computer that has the key:

```
cd backend
python evals/run_voice_eval.py                         # Gemini TTS speaks English, Tamil and mixed phrases
python evals/run_voice_eval.py --samples ~/joe-voice   # plus your own NAME.webm + NAME.txt recordings
```

It scores both providers (character error rate, and whether Tamil came back in
Tamil script) and writes `evals/reports/<date>-voice.md` ending with the
`AI_TRANSCRIBE_*_PROVIDER` values to use.

**Result on 14 Dec 2026** (free-tier key, macOS voices Rishi and Vani, 9 clips,
36 calls, no errors; synthetic speech, so real voices and noise are still to
test):

| Provider | Speech | Character error rate | Tamil kept in Tamil script | Median time |
| --- | --- | --- | --- | --- |
| transcribe (gemini-transcribe-1) | English | 0.00 | | 4.5 s |
| transcribe | Tamil and mixed | 0.17 | 100% | 4.2 s |
| gemini (gemini-3.5-flash-lite) | English | 0.08 | | 2.3 s |
| gemini | Tamil and mixed | 0.22 | 92% | 1.9 s |

Neither provider ever translated Tamil. `transcribe` was exact on pure Tamil
except "500 ரூபாய்" written as "₹500"; in mixed speech it writes English words
in Tamil script ("order" → ஆர்டர்). `gemini` kept English words in English
letters more often but twice changed meaning ("order" → "rider") and once
wrote Tamil in English letters, so `transcribe` is the default for both.

## 10. Known limits

- Joe acts only through the five confirmed action kinds above. It never
  cancels orders, moves money, tops up wallets or changes settings.
- There is no nutrition data, so Joe gives no calorie or protein figures for
  menu items.
- The router understands short, common phrasings; anything else needs Gemini,
  so in basic mode Joe can answer fewer questions.
- Joe's look is the approved mascot art; see "Joe the mascot" below.
- The panel's own labels are English; Joe answers in the user's language.
  Order status words inside a Tamil or Sinhala reply are filled in English.
- Voice input understands English and Tamil (and a mix). Sinhala speech is not
  offered. In mixed Tamil-English, English words may come back in Tamil script
  (ஆர்டர் for "order"); the person can edit before sending. Tamil was checked
  with synthetic voices only.
- Sinhala is beta until native speakers review it (average 4 of 5 or better).
- Keyword search can miss questions phrased very differently from the help
  text; Gemini embeddings are the next step if the evaluation shows misses.
