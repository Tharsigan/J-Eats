# J Eats architecture

![J Eats system architecture](images/architecture.png)

Source: [`architecture.svg`](architecture.svg) (open it in a browser or edit
it in any SVG editor such as Inkscape or draw.io). Dashed boxes are optional
or not built yet.

## Layers

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Users | Web browser on laptop or phone | Four roles: customer (student/staff), student rider, cafeteria staff, administrator |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind 4, zustand | Role workspaces, route guard (`proxy.ts`), typed service layer `lib/api/*`, optional browser mock database |
| Backend | Flask 3.1 (Python), PyJWT, PyMySQL | REST API `/api/*` (123 routes in 15 blueprints), business rules, background jobs, email sender, live notification stream |
| Database | MariaDB 10.11 (MySQL-compatible) | 40 tables, built from `schema.sql` + `seed.sql` + migrations 001 to 009 |
| External | PayHere, SMTP server, Google Gemini API, local file storage, GitHub Actions | Card payments (optional), email (optional), Joe the AI assistant (optional, server-side key), uploaded documents and photos, CI |

## Component view

```mermaid
flowchart TB
    subgraph Users
        CU[Customer]
        RI[Student rider]
        CA[Cafeteria staff]
        AD[Administrator]
    end

    subgraph FE["Next.js frontend"]
        PG["Role workspaces<br/>app/customer · courier · cafeteria · admin"]
        PX["proxy.ts route guard"]
        SV["lib/api service layer"]
        MK[("lib/mock-db<br/>localStorage demo")]
    end

    subgraph BE["Flask API /api"]
        RT["routes/* blueprints"]
        AU["auth.py · security.py"]
        OF["order_flow.py · inventory.py · kitchen_queue.py"]
        FI["finance.py · payments.py"]
        NO["notifier.py · analytics.py · listing.py"]
        BG["background.py · mailer.py<br/>worker threads"]
        DB["db.py · migrate.py"]
        JO["assistant/ (Joe)<br/>read-only tools · answer checks"]
    end

    MDB[("MariaDB j_eats<br/>40 tables")]
    PH["PayHere gateway<br/>(optional)"]
    SM["SMTP server<br/>(optional)"]
    GM["Google Gemini API<br/>(optional)"]
    FS[["backend/uploads<br/>documents · photos"]]

    CU & RI & CA & AD --> PG
    PG --> PX
    PG --> SV
    SV -- "mock mode" --> MK
    SV -- "REST + JWT, SSE" --> RT
    RT --> AU & OF & FI & NO
    OF --> FI
    AU & OF & FI & NO & BG --> DB
    DB --> MDB
    FI <--> PH
    BG --> SM
    RT --> JO
    JO --> DB
    JO <--> GM
    RT --> FS
```

## Request flow: asking Joe

1. The chat panel posts the message to `POST /api/ai/conversations/<id>/messages`.
2. Flask checks the token, that Joe is on, the privacy notice, that the
   conversation is the user's, the usage limits and the one-at-a-time lease,
   and removes personal details from the message.
3. `assistant/service.py` sends the instructions, a short context line and the
   recent history to Gemini with the tools allowed for the user's role.
   Gemini asks for tools; Flask runs them as the user (read-only SQL with
   owner filters) and returns trimmed results, at most 5 calls.
4. Gemini answers with text, ids and placeholders. `assistant/answer.py` keeps
   only ids a tool returned, re-reads them from MariaDB, builds the cards and
   fills every price, status and balance from the database.
5. Both messages and a metrics row (no text) are saved, and the reply goes
   back to the panel. Details: [joe-assistant.md](joe-assistant.md).

## Request flow: placing an order

```mermaid
sequenceDiagram
    participant B as Browser (customer)
    participant N as Next.js page
    participant A as Flask /api/orders
    participant D as MariaDB
    B->>N: Checkout
    N->>A: POST /api/orders (Bearer JWT, lines, payment, slot)
    A->>D: re-read user (status, token_version)
    A->>D: BEGIN
    A->>D: read prices, stock, settings, promo
    A->>D: insert orders + order_lines, move stock, debit wallet, ledger rows, notifications, email_outbox
    A->>D: COMMIT
    A-->>N: 201 {orders, total, paymentRef, dietWarnings}
    N-->>B: Track Order page
    A--)B: notification stream wakes the cafeteria's bell
```

## Deployment view (planned, not done)

Nothing is deployed. The proposal planned Vercel for the frontend and Render
or AWS for the backend. The pieces that deployment needs are listed in the
[technical document](technical-document.md#9-security-summary): production
secrets, HTTPS, a threaded WSGI server for the event stream, a managed
MariaDB/MySQL database, a public `API_PUBLIC_URL` for PayHere callbacks and
an SMTP account.
