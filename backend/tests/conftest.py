"""Test fixtures.

The tests build a THROWAWAY database (default name `j_eats_test`) from
database/schema.sql + seed.sql + every file in database/migrations/ (applied
with the real migrate.py runner) before every test, and drop it at the end.
They never connect to `j_eats`. Point them at a MariaDB/MySQL server with:

    TEST_DB_HOST=127.0.0.1 TEST_DB_PORT=3307 TEST_DB_USER=root TEST_DB_PASSWORD= pytest
"""
import os
import re
import sys
from pathlib import Path

import pymysql
import pytest
from pymysql.constants import CLIENT

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))

TEST_DB = os.getenv("TEST_DB_NAME", "j_eats_test")
if TEST_DB == "j_eats" or not re.fullmatch(r"[A-Za-z0-9_]+", TEST_DB):
    raise RuntimeError("TEST_DB_NAME must be a separate, disposable database (not j_eats).")

SERVER = dict(
    host=os.getenv("TEST_DB_HOST", "127.0.0.1"),
    port=int(os.getenv("TEST_DB_PORT", "3307")),
    user=os.getenv("TEST_DB_USER", "root"),
    password=os.getenv("TEST_DB_PASSWORD", ""),
)


def _sql(name: str) -> str:
    text = (REPO / "database" / name).read_text(encoding="utf-8")
    # Retarget the scripts at the test database instead of j_eats.
    text = re.sub(r"CREATE DATABASE IF NOT EXISTS j_eats\b", f"CREATE DATABASE IF NOT EXISTS `{TEST_DB}`", text)
    text = re.sub(r"\bUSE j_eats;", f"USE `{TEST_DB}`;", text)
    assert "j_eats;" not in text.replace(f"`{TEST_DB}`;", "")
    return text


SCHEMA, SEED = _sql("schema.sql"), _sql("seed.sql")


def _migrations():
    import migrate

    return migrate.discover()


MIGRATIONS = _migrations()


def _server(**kw):
    return pymysql.connect(**SERVER, charset="utf8mb4", client_flag=CLIENT.MULTI_STATEMENTS, autocommit=True, **kw)


def _run_script(script: str):
    conn = _server()
    try:
        with conn.cursor() as cur:
            cur.execute(script)
            while cur.nextset():
                pass
    finally:
        conn.close()


@pytest.fixture(scope="session", autouse=True)
def _database_server():
    try:
        _server().close()
    except pymysql.MySQLError as exc:
        pytest.skip(f"No test MariaDB/MySQL server reachable at {SERVER['host']}:{SERVER['port']}: {exc}")
    yield
    _run_script(f"DROP DATABASE IF EXISTS `{TEST_DB}`;")


def _apply_migrations():
    import migrate

    conn = pymysql.connect(**SERVER, database=TEST_DB, charset="utf8mb4", autocommit=False)
    try:
        migrate.apply_pending(conn, MIGRATIONS, log=lambda _msg: None)
    finally:
        conn.close()


@pytest.fixture()
def fresh_db():
    """Same order as a real install: schema.sql, seed.sql, then python migrate.py."""
    _run_script(f"DROP DATABASE IF EXISTS `{TEST_DB}`;" + SCHEMA + SEED)
    _apply_migrations()
    # Riders must have a mobile number before accepting jobs (require_rider_phone). The seed
    # leaves phones empty (real riders add their own), so the test riders get test numbers here.
    _run_script(f"USE `{TEST_DB}`; UPDATE users SET phone = '+94770000001' WHERE id = 'u_cou';"
                "UPDATE users SET phone = '+94770000002' WHERE id = 'u_cou_2';")


@pytest.fixture()
def app(fresh_db, tmp_path):
    from app import create_app
    from config import Config

    class TestConfig(Config):
        TESTING = True
        DEBUG = False
        DB_HOST = SERVER["host"]
        DB_PORT = SERVER["port"]
        DB_USER = SERVER["user"]
        DB_PASSWORD = SERVER["password"]
        DB_NAME = TEST_DB
        JWT_SECRET = "test-secret-" + "x" * 40
        # Independent MFA key (32 bytes base64url). Production requires this; tests set it explicitly
        # so encrypt/decrypt never depends on the JWT_SECRET derivation path.
        MFA_ENCRYPTION_KEY = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        JWT_EXPIRES_MINUTES = 30
        UPLOAD_FOLDER = str(tmp_path / "uploads")
        GEMINI_API_KEY = "test-key-not-real"  # never the key from backend/.env
        # Ignore a developer's VAPID keys in backend/.env so push stays off unless a test turns it on.
        VAPID_PUBLIC_KEY = ""
        VAPID_PRIVATE_KEY = ""
        AI_ENABLED = True
        # Joe 1 tests script every Gemini turn: the router, cache and call meter stay out of their way.
        # tests/test_joe2_*.py switch them on where they are tested.
        AI_ROUTER_ENABLED = False
        AI_CACHE_SECONDS = 0
        AI_GEMINI_RPM = 100000
        AI_GEMINI_RPD = 1000000
        # Tests may simulate card payments (marked provider='simulated'); the app refuses this mode elsewhere.
        PAYMENT_GATEWAY = "simulated"
        LIVE_HUB_ENABLED = False  # no polling thread against a database each test drops; poke() still wakes streams
        # Sensitive admin actions ask for the password again (sessions.require_recent_auth). The older tests
        # drive those routes directly; tests/test_campus_shield_sessions.py switches it on and tests it.
        REAUTH_ENABLED = False
        # Admin and cafeteria sign-ins need a second factor in production (MFA_REQUIRED_ROLES). The older tests
        # sign those roles in with a password only; tests/test_campus_shield_mfa.py switches the policy on.
        MFA_REQUIRED_ROLES = ()

    return create_app(TestConfig)


@pytest.fixture()
def commission_on(fresh_db, sql):
    """Turn the dormant commission switch on, to test the commission path J Eats keeps for later.

    J Eats charges 0% (platform_settings.commission_enabled = FALSE); the cafeterias keep
    their configured rate (10% in the seed), which is what these tests then charge."""
    sql("UPDATE platform_settings SET commission_enabled = TRUE WHERE id = 1")


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def sql():
    """Read the test database directly, the way you would in phpMyAdmin."""
    conn = pymysql.connect(**SERVER, database=TEST_DB, charset="utf8mb4", autocommit=True,
                           cursorclass=pymysql.cursors.DictCursor)

    def run(statement, params=None):
        with conn.cursor() as cur:
            cur.execute(statement, params)
            return list(cur.fetchall())

    yield run
    conn.close()


def login(client, role, identifier, password="demo123", **extra):
    return client.post("/api/auth/login", json={"role": role, "identifier": identifier, "password": password, **extra})


@pytest.fixture()
def admin_headers(client):
    res = login(client, "admin", "admin@jeats.lk")
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture()
def customer_headers(client):
    res = login(client, "customer", "mira.demo@example.edu", customerSubRole="student")
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def emailed_token(sql, to, kind):
    """The one-time token in the newest `kind` email queued for `to` (read from email_outbox)."""
    rows = sql(
        "SELECT body_text FROM email_outbox WHERE to_email=%s AND kind=%s ORDER BY id DESC LIMIT 1", (to, kind)
    )
    assert rows and rows[0]["body_text"], f"no {kind} email queued for {to}"
    found = re.search(r"\?token=([A-Za-z0-9_-]+)", rows[0]["body_text"])
    assert found, "email has no link with a token"
    return found.group(1)


def confirm_email(client, sql, email):
    """Click the confirmation link the API emailed to `email`."""
    res = client.post("/api/auth/verify-email", json={"token": emailed_token(sql, email, "verify_email")})
    assert res.status_code == 200, res.get_json()
    return res


# ---------------------------------------------------------------- opening hours
@pytest.fixture(autouse=True)
def _before_closing_time(monkeypatch):
    """Every test: cafeterias count as before their closing time, so a test placing a
    same-day order passes whatever the clock says. tests/test_opening_hours.py puts the
    real rule back with the `real_closing_hours` fixture."""
    import catalog

    monkeypatch.setattr(catalog, "closed_for_today", lambda row, now=None: False)
    monkeypatch.setattr(catalog, "not_open_yet", lambda row, now=None: False)
    monkeypatch.setattr(catalog, "slot_outside_hours", lambda row, slot: False)
    # ... and every slot counts as far enough ahead (tests/test_opening_hours.py and tests/test_preorder_timing.py
    # put the real 30- and 60-minute rules back with `real_slot_lead`).
    monkeypatch.setattr(catalog, "slot_too_soon", lambda slot, day, now=None, lead=None: False)


@pytest.fixture
def real_closing_hours(monkeypatch):
    """Undo _before_closing_time and return a setter for the campus clock: clock(hour, minute)."""
    import catalog
    import routes.orders as orders_routes
    from datetime import datetime
    from zoneinfo import ZoneInfo

    monkeypatch.setattr(catalog, "closed_for_today", REAL_CLOSED_FOR_TODAY)
    monkeypatch.setattr(catalog, "not_open_yet", REAL_NOT_OPEN_YET)
    monkeypatch.setattr(catalog, "slot_outside_hours", REAL_SLOT_OUTSIDE_HOURS)

    def clock(hour: int, minute: int = 0):
        fixed = datetime.now(ZoneInfo("Asia/Colombo")).replace(hour=hour, minute=minute, second=0, microsecond=0)
        monkeypatch.setattr(catalog, "local_now", lambda: fixed)
        monkeypatch.setattr(orders_routes, "local_now", lambda: fixed)
        return fixed

    return clock


@pytest.fixture
def real_slot_lead(monkeypatch, real_closing_hours):
    """Put the real slot lead rules (30 minutes, 60 for pre-orders and counter-paid delivery) back; returns the same clock(hour, minute) setter."""
    import catalog
    import routes.menu as menu_routes

    monkeypatch.setattr(catalog, "slot_too_soon", REAL_SLOT_TOO_SOON)

    def clock(hour: int, minute: int = 0):
        fixed = real_closing_hours(hour, minute)
        monkeypatch.setattr(menu_routes, "local_now", lambda: fixed)
        return fixed

    return clock


def _real_closed_for_today():
    import catalog

    return catalog.closed_for_today, catalog.slot_too_soon, catalog.not_open_yet, catalog.slot_outside_hours


REAL_CLOSED_FOR_TODAY, REAL_SLOT_TOO_SOON, REAL_NOT_OPEN_YET, REAL_SLOT_OUTSIDE_HOURS = _real_closed_for_today()


# ---------------------------------------------------------------- Joe (assistant/)
@pytest.fixture(autouse=True)
def _no_real_gemini(monkeypatch):
    """Every test: a Gemini call that a test did not script fails loudly instead of reaching Google."""
    from assistant import control, gemini_client

    def refuse(**_kw):
        raise RuntimeError("A test tried to call the real Gemini API. Use the fake_gemini fixture.")

    monkeypatch.setattr(gemini_client, "_session_factory", refuse)
    from assistant import transcribe

    def refuse_client(*_a, **_kw):
        raise RuntimeError("A test tried to call the real Gemini transcription API. Use the fake_voice fixture.")

    monkeypatch.setattr(transcribe, "_client", refuse_client)
    control.reset()
    yield
    control.reset()


class FakeGemini:
    """Replays scripted turns in order. Each item is a Call, a list of Calls, a Turn, or an exception to raise.

        fake_gemini.script(call("search_menu", max_price=500), answer("Try {{name:m_rolls}}", refs=[...]))
    """

    def __init__(self):
        self.turns = []
        self.sessions = []

    def script(self, *turns):
        self.turns.extend(turns)

    def factory(self, *, system, history, tools):
        session = FakeSession(self, system, history, tools)
        self.sessions.append(session)
        return session

    @property
    def last(self):
        return self.sessions[-1]


class FakeSession:
    def __init__(self, fake, system, history, tools):
        self.fake, self.system, self.history, self.tools = fake, system, list(history), tools
        self.user_texts, self.tool_results, self.allowed = [], [], []

    def _next(self, allowed):
        from assistant.gemini_client import Call, Turn

        self.allowed.append(list(allowed))
        if not self.fake.turns:
            raise AssertionError("FakeGemini ran out of scripted turns")
        item = self.fake.turns.pop(0)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, Turn):
            return item
        calls = item if isinstance(item, list) else [item]
        assert all(isinstance(c, Call) for c in calls)
        return Turn(calls=calls, input_tokens=100, output_tokens=20)

    def send_user(self, text, allowed):
        self.user_texts.append(text)
        return self._next(allowed)

    def send_tool_results(self, results, allowed):
        self.tool_results.append(results)
        return self._next(allowed)


def call(name, **args):
    from assistant.gemini_client import Call

    return Call(id=f"call_{name}", name=name, args=args)


def answer(reply, refs=None, follow_ups=None, language="en"):
    args = {"reply": reply, "language": language}
    if refs is not None:
        args["refs"] = refs
    if follow_ups is not None:
        args["follow_ups"] = follow_ups
    return call("answer", **args)


@pytest.fixture()
def fake_gemini(monkeypatch):
    from assistant import gemini_client

    fake = FakeGemini()
    monkeypatch.setattr(gemini_client, "_session_factory", fake.factory)
    monkeypatch.setattr(gemini_client, "sdk_available", lambda: True)
    return fake


def joe_ready(client, headers):
    """Accept the privacy notice and open a conversation. Returns the conversation id."""
    version = client.get("/api/ai/status").get_json()["noticeVersion"]
    res = client.post("/api/ai/privacy/accept", json={"noticeVersion": version}, headers=headers)
    assert res.status_code == 200, res.get_json()
    res = client.post("/api/ai/conversations", headers=headers)
    assert res.status_code == 201, res.get_json()
    return res.get_json()["id"]


def ask(client, headers, conv_id, message, client_id=None, **extra):
    import uuid

    return client.post(f"/api/ai/conversations/{conv_id}/messages",
                       json={"message": message, "clientMessageId": client_id or str(uuid.uuid4()), **extra},
                       headers=headers)


# ---------------------------------------------------------------- live-order cap
@pytest.fixture(autouse=True)
def _no_live_order_cap(monkeypatch):
    """Every test: no cap on live orders, so tests placing several orders for the seeded customer
    (who already has live orders) keep working. tests/test_order_rules.py puts the real cap back
    with the `live_order_cap` fixture. The one-canteen-per-cart rule always applies."""
    import order_rules

    monkeypatch.setattr(order_rules, "MAX_ACTIVE_ORDERS", 10_000)


@pytest.fixture
def live_order_cap(monkeypatch):
    """The real cap (2 live orders) back on; returns a setter for SAME_CANTEEN_LIVE_ORDERS_OK."""
    import order_rules

    monkeypatch.setattr(order_rules, "MAX_ACTIVE_ORDERS", 2)

    def same_canteen(ok: bool):
        monkeypatch.setattr(order_rules, "SAME_CANTEEN_LIVE_ORDERS_OK", ok)

    return same_canteen
