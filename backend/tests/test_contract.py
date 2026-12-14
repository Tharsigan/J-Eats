"""Frontend <-> backend contract.

Checks that every live call in lib/api/*.ts has a Flask route, that responses
carry every required field of the TypeScript types the frontend expects
(read straight from lib/types.ts and lib/api/*.ts, so the test follows the
types), that every protected route enforces sign-in and role, and that writes
made through the API are what the next read returns and what MariaDB holds.
"""
import re

import pytest

from conftest import REPO, login

TS_FILES = [REPO / "lib" / "types.ts", *sorted((REPO / "lib" / "api").glob("*.ts"))]


# --------------------------------------------------------------- TS parsing
def _ts_object_types() -> dict[str, dict[str, bool]]:
    """{TypeName: {field: required}} for every `export type X = { ... }` (or `A & { ... }`)."""
    types: dict[str, dict[str, bool]] = {}
    for path in TS_FILES:
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"export type (\w+)\s*=\s*([^{;]*?)\{", text):
            name, depth, i = m.group(1), 1, m.end()
            body_start = i
            while depth and i < len(text):
                depth += {"{": 1, "}": -1}.get(text[i], 0)
                i += 1
            body = text[body_start : i - 1]
            fields, d = {}, 0
            for line in body.splitlines():
                if d == 0:
                    fm = re.match(r"\s*(\w+)(\?)?\s*:", line)
                    if fm:
                        fields[fm.group(1)] = fm.group(2) is None
                d += line.count("{") - line.count("}")
            # `CampusLocation = MapPoint & {...}`: include the base type's fields.
            for base in re.findall(r"(\w+)\s*&", m.group(2)):
                fields = {**types.get(base, {}), **fields}
            types[name] = fields
    return types


TYPES = _ts_object_types()


def required(type_name: str) -> set[str]:
    assert type_name in TYPES, f"type {type_name} not found in lib/"
    return {k for k, req in TYPES[type_name].items() if req}


def assert_shape(obj, type_name: str, where: str):
    assert isinstance(obj, dict), f"{where}: expected an object, got {type(obj).__name__}"
    missing = required(type_name) - obj.keys()
    assert not missing, f"{where}: {type_name} is missing {sorted(missing)}"


# ----------------------------------------------------------- route coverage
def _frontend_paths() -> set[tuple[str, str]]:
    """(METHOD, path-pattern) for every apiFetch / apiFetchOptional / apiFetchBlob call."""
    calls = set()
    for path in sorted((REPO / "lib" / "api").glob("*.ts")):
        if path.name == "client.ts":
            continue
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"apiFetch(?:Optional|Blob)?(?:<[^>]*>)?\(\s*([`\"])(.+?)\1(.{0,120})", text, re.S):
            url, rest = m.group(2), m.group(3)
            method = re.search(r'method:\s*"(\w+)"', rest)
            # An optional query suffix like ${date ? `?date=${date}` : ""} ends the match early,
            # leaving an unclosed "${...": drop it.
            url = re.sub(r"\$\{[^}]*$", "", url)
            url = url.split("?")[0]
            url = re.sub(r"\$\{[^}]+\}", "<p>", url)
            calls.add(((method.group(1) if method else "GET"), url))
    # fetchVerificationDocument passes a URL the API itself returned.
    calls.add(("GET", "/admin/documents/<p>"))
    return calls


def _flask_paths(app) -> set[tuple[str, str]]:
    out = set()
    for rule in app.url_map.iter_rules():
        path = re.sub(r"<[^>]+>", "<p>", rule.rule.removeprefix("/api"))
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            out.add((method, path))
    return out


def test_every_frontend_call_has_a_flask_route(app):
    frontend = _frontend_paths()
    assert len(frontend) > 60, "parser found too few apiFetch calls; check the regex"
    missing = frontend - _flask_paths(app)
    assert not missing, f"lib/api calls with no Flask route: {sorted(missing)}"


# ------------------------------------------------------------ auth helpers
@pytest.fixture()
def tokens(client):
    def get(role, ident, **extra):
        res = login(client, role, ident, **extra)
        assert res.status_code == 200, res.get_json()
        body = res.get_json()
        assert_shape(body["user"], "User", f"login {role}")
        return {"Authorization": f"Bearer {body['token']}"}

    return {
        "customer": get("customer", "mira.demo@example.edu", customerSubRole="student"),
        "cafeteria": get("cafeteria", "canteen@sjp.ac.lk"),
        "courier": get("courier", "ari@sjp.ac.lk"),
        "admin": get("admin", "admin@jeats.lk"),
    }


# ---------------------------------------------------------- response shapes
LIST_SHAPES = [
    # (role or None, path, element type)
    (None, "/api/menu", "MenuItem"),
    (None, "/api/menu/m_kottu/related", "MenuItem"),
    (None, "/api/vendors", "Vendor"),
    (None, "/api/reviews", "Review"),
    (None, "/api/menu/m_rice_curry/reviews", "Review"),
    (None, "/api/slots", "TimeSlot"),
    (None, "/api/stalls", "Stall"),
    (None, "/api/locations", "CampusLocation"),
    (None, "/api/dietary-tags", "DietaryTag"),
    ("admin", "/api/admin/stalls", "AdminStall"),
    ("customer", "/api/orders/mine", "Order"),
    ("customer", "/api/notifications", "Notification"),
    ("cafeteria", "/api/cafeteria/menu", "MenuItem"),
    ("cafeteria", "/api/cafeteria/inventory", "InventoryRow"),
    ("cafeteria", "/api/cafeteria/orders", "Order"),
    ("courier", "/api/courier/jobs", "CourierJob"),
    ("admin", "/api/orders", "Order"),
    ("admin", "/api/admin/orders", "Order"),
    ("admin", "/api/admin/users", "User"),
    ("admin", "/api/admin/approvals", "VerificationApplication"),
    ("admin", "/api/admin/ledger", "LedgerEntry"),
    ("admin", "/api/admin/logs", "SystemLog"),
    ("admin", "/api/admin/couriers/performance", "CourierPerformanceRow"),
    ("admin", "/api/admin/promos", "Promo"),
    ("admin", "/api/admin/vendors/finance", "VendorFinance"),
]

OBJECT_SHAPES = [
    (None, "/api/menu/m_kottu", "MenuItem"),
    (None, "/api/vendors/v_cc", "Vendor"),
    ("customer", "/api/wallet", "Wallet"),
    ("customer", "/api/auth/me", "User"),
    ("customer", "/api/orders/JE-1042", "Order"),
    ("customer", "/api/admin/settings", "PlatformSettings"),
    ("cafeteria", "/api/cafeteria/vendor", "Vendor"),
    ("cafeteria", "/api/cafeteria/stats?range=week", "VendorStats"),
    ("cafeteria", "/api/cafeteria/analytics?range=week", "CafeteriaAnalytics"),
    ("courier", "/api/courier/performance", "CourierPerformance"),
    ("admin", "/api/admin/analytics?range=all", "PlatformAnalytics"),
    ("courier", "/api/courier/stats", "RiderStats"),
    ("customer", "/api/me/preferences", "DietPreferences"),
    ("admin", "/api/admin/stats?range=week", "PlatformStats"),
    ("admin", "/api/admin/finance/summary?range=all", "FinanceSummary"),
    ("admin", "/api/admin/finance/reconcile", "ReconcileResult"),
    ("cafeteria", "/api/cafeteria/finance", "CafeteriaFinance"),
    ("customer", "/api/ai/status", "AssistantStatus"),
    ("admin", "/api/admin/ai/usage?range=week", "AssistantUsage"),
]


@pytest.mark.parametrize("role,path,type_name", LIST_SHAPES, ids=[p for _, p, _ in LIST_SHAPES])
def test_list_responses_match_frontend_types(client, tokens, sql, role, path, type_name):
    if path == "/api/courier/jobs":  # the seed has no rider jobs; open one like a delivery order would
        sql("INSERT INTO courier_jobs (id, order_id, pickup_from, drop_to, payout, distance_m, items) "
            "VALUES ('j_contract', 'JE-1042', 'Central Canteen', 'Library steps', 150, 400, 2)")
    res = client.get(path, headers=tokens[role] if role else None)
    assert res.status_code == 200, res.get_json()
    data = res.get_json()
    assert isinstance(data, list) and data, f"{path} returned no rows from the seeded database"
    for i, row in enumerate(data):
        assert_shape(row, type_name, f"{path}[{i}]")


@pytest.mark.parametrize("role,path,type_name", OBJECT_SHAPES, ids=[p for _, p, _ in OBJECT_SHAPES])
def test_object_responses_match_frontend_types(client, tokens, role, path, type_name):
    res = client.get(path, headers=tokens[role] if role else None)
    assert res.status_code == 200, res.get_json()
    assert_shape(res.get_json(), type_name, path)


def test_wallet_transactions_match_frontend_types(client, tokens):
    txns = client.get("/api/wallet", headers=tokens["customer"]).get_json()["txns"]
    assert txns
    for t in txns:
        assert_shape(t, "WalletTxn", "/api/wallet txns")


def test_orders_carry_order_lines(client, tokens):
    for order in client.get("/api/orders/mine", headers=tokens["customer"]).get_json():
        for line in order["lines"]:
            assert_shape(line, "OrderLine", f"order {order['id']} lines")


# ------------------------------------------------------- sign-in and roles
PROTECTED = [
    # (method, path, roles allowed)
    ("GET", "/api/admin/approvals", {"admin"}),
    ("POST", "/api/admin/approvals/x", {"admin"}),
    ("POST", "/api/admin/approvals/bulk", {"admin"}),
    ("POST", "/api/admin/approvals/x/resend-verification", {"admin"}),
    ("GET", "/api/admin/documents/1", {"admin"}),
    ("GET", "/api/admin/users", {"admin"}),
    ("POST", "/api/admin/users/x/status", {"admin"}),
    ("GET", "/api/admin/ledger", {"admin"}),
    ("GET", "/api/admin/logs", {"admin"}),
    ("GET", "/api/admin/analytics/peak", {"admin"}),
    ("GET", "/api/admin/analytics", {"admin"}),
    ("GET", "/api/admin/couriers/performance", {"admin"}),
    ("GET", "/api/cafeteria/analytics", {"cafeteria"}),
    ("GET", "/api/courier/performance", {"courier"}),
    ("GET", "/api/admin/orders", {"admin"}),
    ("POST", "/api/admin/orders/x/status", {"admin"}),
    ("POST", "/api/admin/orders/x/cancel", {"admin"}),
    ("GET", "/api/admin/security-audit", {"admin"}),
    ("GET", "/api/admin/security/summary", {"admin"}),
    ("GET", "/api/admin/security/alerts", {"admin"}),
    ("POST", "/api/admin/security/alerts/x/acknowledge", {"admin"}),
    ("GET", "/api/admin/security/sessions", {"admin"}),
    ("DELETE", "/api/admin/security/sessions/x", {"admin"}),
    ("POST", "/api/admin/security/users/x/sessions/revoke-all", {"admin"}),
    ("GET", "/api/admin/security/users/x/mfa", {"admin"}),
    ("GET", "/api/admin/stats", {"admin"}),
    ("PUT", "/api/admin/settings", {"admin"}),
    # Demo reset is switched off against MariaDB: everyone, admin included, gets 403.
    ("POST", "/api/admin/reset", set()),
    ("GET", "/api/orders", {"admin"}),
    ("GET", "/api/cafeteria/vendor", {"cafeteria"}),
    ("PATCH", "/api/cafeteria/vendor", {"cafeteria"}),
    ("GET", "/api/cafeteria/menu", {"cafeteria"}),
    ("POST", "/api/cafeteria/menu", {"cafeteria"}),
    ("DELETE", "/api/cafeteria/menu/x", {"cafeteria"}),
    ("GET", "/api/cafeteria/inventory", {"cafeteria"}),
    ("PATCH", "/api/cafeteria/inventory/x", {"cafeteria"}),
    ("GET", "/api/cafeteria/inventory/history", {"cafeteria"}),
    ("GET", "/api/cafeteria/queue", {"cafeteria"}),
    ("POST", "/api/cafeteria/queue", {"cafeteria"}),
    ("GET", "/api/cafeteria/orders", {"cafeteria"}),
    ("POST", "/api/cafeteria/orders/x/status", {"cafeteria"}),
    ("POST", "/api/cafeteria/orders/x/reject", {"cafeteria"}),
    ("GET", "/api/cafeteria/direct-payments", {"cafeteria"}),
    ("POST", "/api/cafeteria/orders/x/direct-payment", {"cafeteria"}),
    ("POST", "/api/cafeteria/orders/x/direct-payment/reject", {"cafeteria"}),
    ("POST", "/api/cafeteria/refunds/x/returned", {"cafeteria"}),
    ("GET", "/api/cafeteria/stats", {"cafeteria"}),
    ("GET", "/api/courier/jobs", {"courier"}),
    ("GET", "/api/courier/jobs/active", {"courier"}),
    ("POST", "/api/courier/jobs/x/accept", {"courier"}),
    ("POST", "/api/courier/jobs/x/decline", {"courier"}),
    ("POST", "/api/courier/jobs/x/pickup", {"courier"}),
    ("POST", "/api/courier/jobs/x/complete", {"courier"}),
    ("GET", "/api/courier/status", {"courier"}),
    ("POST", "/api/courier/status", {"courier"}),
    ("POST", "/api/courier/presence", {"courier"}),
    ("DELETE", "/api/courier/presence", {"courier"}),
    ("GET", "/api/admin/dispatch", {"admin"}),
    ("GET", "/api/admin/jobs/x/candidates", {"admin"}),
    ("POST", "/api/admin/jobs/x/assign", {"admin"}),
    ("PUT", "/api/admin/dispatch/settings", {"admin"}),
    ("POST", "/api/orders/x/complaints", {"customer"}),
    ("GET", "/api/complaints/mine", {"customer"}),
    ("GET", "/api/complaints/x", {"customer", "admin"}),
    ("POST", "/api/complaints/x/messages", {"customer", "admin"}),
    ("POST", "/api/complaints/x/evidence", {"customer"}),
    ("GET", "/api/complaints/x/evidence/1", {"customer", "admin"}),
    ("GET", "/api/me/refunds", {"customer"}),
    ("GET", "/api/admin/complaints", {"admin"}),
    ("POST", "/api/admin/complaints/x/investigate", {"admin"}),
    ("POST", "/api/admin/complaints/x/resolve", {"admin"}),
    ("POST", "/api/admin/complaints/x/reject", {"admin"}),
    ("GET", "/api/cafeteria/complaints", {"cafeteria"}),
    ("DELETE", "/api/admin/reviews/x", {"admin"}),
    ("GET", "/api/courier/stats", {"courier"}),
    ("POST", "/api/courier/withdraw", {"courier"}),
    ("GET", "/api/courier/payouts", {"courier"}),
    ("GET", "/api/admin/finance/summary", {"admin"}),
    ("GET", "/api/admin/finance/reconcile", {"admin"}),
    ("GET", "/api/admin/finance/transactions", {"admin"}),
    ("GET", "/api/admin/payouts", {"admin"}),
    ("POST", "/api/admin/payouts/x/approve", {"admin"}),
    ("POST", "/api/admin/payouts/x/reject", {"admin"}),
    ("GET", "/api/admin/refunds", {"admin"}),
    ("POST", "/api/admin/refunds/x/sent", {"admin"}),
    ("POST", "/api/admin/refunds/x/failed", {"admin"}),
    ("GET", "/api/admin/vendors/finance", {"admin"}),
    ("PATCH", "/api/admin/vendors/x/commission", {"admin"}),
    ("POST", "/api/admin/vendors/x/settlements", {"admin"}),
    ("GET", "/api/admin/settlements", {"admin"}),
    ("GET", "/api/admin/promos", {"admin"}),
    ("POST", "/api/admin/promos", {"admin"}),
    ("PATCH", "/api/admin/promos/x", {"admin"}),
    ("GET", "/api/cafeteria/promos", {"cafeteria"}),
    ("POST", "/api/cafeteria/promos", {"cafeteria"}),
    ("PATCH", "/api/cafeteria/promos/x", {"cafeteria"}),
    ("GET", "/api/admin/rider-fee-claims", {"admin"}),
    ("GET", "/api/admin/rider-fee-claims/summary", {"admin"}),
    ("GET", "/api/admin/rider-compensations", {"admin"}),
    ("POST", "/api/admin/rider-fee-claims/x/confirm", {"admin"}),
    ("POST", "/api/admin/rider-fee-claims/x/approve", {"admin"}),
    ("POST", "/api/admin/rider-fee-claims/x/reject", {"admin"}),
    ("POST", "/api/courier/jobs/x/fee-claim", {"courier"}),
    ("POST", "/api/courier/jobs/x/problem", {"courier"}),
    ("GET", "/api/admin/pricing-changes", {"admin"}),
    ("GET", "/api/admin/delivery-problems", {"admin"}),
    ("POST", "/api/admin/delivery-problems/x/retry", {"admin"}),
    ("GET", "/api/cafeteria/finance", {"cafeteria"}),
    ("POST", "/api/promos/check", {"customer"}),
    ("POST", "/api/orders", {"customer"}),
    ("GET", "/api/orders/mine", {"customer"}),
    ("GET", "/api/orders/latest", {"customer"}),
    ("GET", "/api/orders/live", {"customer"}),
    ("POST", "/api/orders/x/cancel", {"customer"}),
    ("POST", "/api/orders/x/reschedule", {"customer"}),
    ("POST", "/api/menu/x/reviews", {"customer"}),
    ("POST", "/api/stalls/x/support", {"customer"}),
    ("GET", "/api/me/preferences", {"customer"}),
    ("PUT", "/api/me/preferences", {"customer"}),
    ("POST", "/api/me/preferences/check", {"customer"}),
    ("GET", "/api/me/addresses", {"customer"}),
    ("POST", "/api/me/addresses", {"customer"}),
    ("PATCH", "/api/me/addresses/x", {"customer"}),
    ("DELETE", "/api/me/addresses/x", {"customer"}),
    ("POST", "/api/orders/x/rating", {"customer"}),
    ("GET", "/api/admin/stalls", {"admin"}),
    ("POST", "/api/admin/stalls", {"admin"}),
    ("PATCH", "/api/admin/stalls/x", {"admin"}),
    ("GET", "/api/admin/stalls/x/donations", {"admin"}),
    ("DELETE", "/api/admin/stalls/x", {"admin"}),
    # Campus Events (students register, admins decide)
    ("POST", "/api/events", {"customer"}),
    ("GET", "/api/events/mine", {"customer"}),
    ("POST", "/api/events/x/cancel", {"customer"}),
    ("GET", "/api/events/conflicts", {"customer", "admin"}),
    ("GET", "/api/admin/events", {"admin"}),
    ("GET", "/api/admin/events/history", {"admin"}),
    ("GET", "/api/admin/events/x", {"admin"}),
    ("POST", "/api/admin/events/x/approve", {"admin"}),
    ("POST", "/api/admin/events/x/reject", {"admin"}),
    ("POST", "/api/admin/events/x/cancel", {"admin"}),
    ("POST", "/api/admin/events/x/keep", {"admin"}),
    # Any signed-in user.
    ("GET", "/api/auth/me", None),
    ("PATCH", "/api/auth/me", None),
    ("PUT", "/api/auth/me/avatar", None),
    ("DELETE", "/api/auth/me/avatar", None),
    ("POST", "/api/auth/change-password", None),
    ("GET", "/api/admin/settings", None),
    ("GET", "/api/notifications", None),
    ("POST", "/api/notifications/x/read", None),
    ("POST", "/api/notifications/read-all", None),
    ("GET", "/api/notifications/unread-count", None),
    ("DELETE", "/api/notifications/x", None),
    ("DELETE", "/api/notifications", None),
    ("GET", "/api/notifications/preferences", None),
    ("PUT", "/api/notifications/preferences", None),
    ("POST", "/api/notifications/stream-ticket", None),
    ("GET", "/api/notifications/push/config", None),
    ("POST", "/api/notifications/push/subscription", None),
    ("DELETE", "/api/notifications/push/subscription", None),
    ("GET", "/api/wallet", None),
    ("GET", "/api/payments/x", None),
    ("GET", "/api/payments/config", None),
    ("POST", "/api/wallet/topup", {"customer"}),
    ("POST", "/api/favourites/x", None),
    ("GET", "/api/orders/x", None),
    ("GET", "/api/orders/x/receipt", None),
    ("GET", "/api/orders/x/receipt-data", None),
    # Joe (any signed-in user; admin-only controls)
    ("POST", "/api/ai/privacy/accept", None),
    ("GET", "/api/ai/conversations", None),
    ("POST", "/api/ai/conversations", None),
    ("DELETE", "/api/ai/conversations", None),
    ("GET", "/api/ai/conversations/x", None),
    ("DELETE", "/api/ai/conversations/x", None),
    ("POST", "/api/ai/conversations/x/messages", None),
    ("GET", "/api/ai/suggestions", None),
    ("POST", "/api/ai/messages/x/feedback", None),
    ("GET", "/api/ai/hint", None),
    ("GET", "/api/ai/actions/x", None),
    ("PATCH", "/api/ai/actions/x", None),
    ("POST", "/api/ai/actions/x/confirm", None),
    ("POST", "/api/ai/actions/x/cancel", None),
    ("POST", "/api/ai/transcribe", None),
    ("GET", "/api/admin/ai/usage", {"admin"}),
    ("PATCH", "/api/admin/ai/settings", {"admin"}),
    # Live tracking, campus drop-offs, chat and the live stream ticket
    ("GET", "/api/campus/dropoffs", None),
    ("POST", "/api/campus/dropoff/resolve", {"customer"}),
    ("PUT", "/api/admin/campus/locations/x/geo", {"admin"}),
    ("POST", "/api/admin/campus/locations", {"admin"}),
    ("POST", "/api/admin/campus/load", {"admin"}),
    ("GET", "/api/courier/jobs/x/tracking", {"courier"}),
    ("POST", "/api/courier/jobs/x/tracking/start", {"courier"}),
    ("PATCH", "/api/courier/jobs/x/tracking", {"courier"}),
    ("POST", "/api/courier/jobs/x/tracking/locations", {"courier"}),
    ("POST", "/api/courier/jobs/x/tracking/arrived", {"courier"}),
    ("POST", "/api/courier/jobs/x/release", {"courier"}),
    ("GET", "/api/orders/x/tracking", {"customer"}),
    ("PUT", "/api/orders/x/dropoff", {"customer"}),
    ("GET", "/api/orders/x/rider-contact", {"customer"}),
    ("PUT", "/api/orders/x/my-location", {"customer"}),
    ("DELETE", "/api/orders/x/my-location", {"customer"}),
    ("GET", "/api/cafeteria/riders/approaching", {"cafeteria"}),
    ("GET", "/api/orders/x/messages", {"customer", "courier"}),
    ("POST", "/api/orders/x/messages", {"customer", "courier"}),
    ("POST", "/api/orders/x/messages/read", {"customer", "courier"}),
    ("POST", "/api/orders/x/messages/1/report", {"customer", "courier"}),
    ("POST", "/api/live/ticket", None),
    ("GET", "/api/orders/x/reorder", {"customer"}),
    ("GET", "/api/courier/deliveries", {"courier"}),
    ("GET", "/api/cafeteria/ads", {"cafeteria"}),
    ("POST", "/api/cafeteria/ads", {"cafeteria"}),
    ("POST", "/api/cafeteria/ads/x/withdraw", {"cafeteria"}),
    ("GET", "/api/admin/ads", {"admin"}),
    ("POST", "/api/admin/ads/x/approve", {"admin"}),
    ("POST", "/api/admin/ads/x/reject", {"admin"}),
    ("GET", "/api/cafeteria/featured", {"cafeteria"}),
    ("PUT", "/api/cafeteria/featured", {"cafeteria"}),
    ("PUT", "/api/cafeteria/featured/x/image", {"cafeteria"}),
    ("DELETE", "/api/cafeteria/featured/x/image", {"cafeteria"}),
    ("POST", "/api/orders/x/reorder", {"customer"}),
    # Campus Shield: device sessions, re-authentication and two-step verification (any signed-in user).
    ("GET", "/api/auth/sessions", None),
    ("DELETE", "/api/auth/sessions/x", None),
    ("POST", "/api/auth/sessions/revoke-others", None),
    ("POST", "/api/auth/logout-all", None),
    ("POST", "/api/auth/reauth", None),
    ("GET", "/api/auth/mfa", None),
    ("POST", "/api/auth/mfa/totp/start", None),
    ("POST", "/api/auth/mfa/email/start", None),
    ("POST", "/api/auth/mfa/sms/start", None),
    ("POST", "/api/auth/mfa/x/confirm", None),
    ("DELETE", "/api/auth/mfa/x", None),
    ("POST", "/api/auth/mfa/recovery-codes", None),
    ("PUT", "/api/auth/mfa/preferred", None),
    ("POST", "/api/admin/users/x/mfa/reset", {"admin"}),
]


def _call(client, method, path, headers=None):
    return client.open(path, method=method, json={} if method != "GET" else None, headers=headers)


@pytest.mark.parametrize("method,path,allowed", PROTECTED, ids=[f"{m} {p}" for m, p, _ in PROTECTED])
def test_protected_routes_need_sign_in_and_the_right_role(client, tokens, method, path, allowed):
    res = _call(client, method, path)
    assert res.status_code == 401, f"{method} {path} without a token -> {res.status_code}"
    bad = _call(client, method, path, {"Authorization": "Bearer not-a-real-token"})
    assert bad.status_code == 401, f"{method} {path} with a forged token -> {bad.status_code}"
    for role, h in tokens.items():
        res = _call(client, method, path, h)
        if allowed is None or role in allowed:
            assert res.status_code not in (401, 403), f"{role} should reach {method} {path}, got {res.status_code}"
        else:
            assert res.status_code == 403, f"{role} must be refused {method} {path}, got {res.status_code}"
        assert res.is_json, f"{method} {path} as {role} did not return JSON"


def test_every_protected_route_is_in_the_matrix(app):
    """A new protected route must be added to PROTECTED above, so its roles are tested."""
    covered = {(m, re.sub(r"/x(?=/|$)|/1(?=/|$)", "/<p>", p.removeprefix("/api"))) for m, p, _ in PROTECTED}
    public = {
        ("GET", "/health"), ("GET", "/health/db"), ("GET", "/health/live"), ("GET", "/locations"), ("GET", "/menu"),
        ("GET", "/menu/<p>"), ("GET", "/menu/<p>/related"), ("GET", "/menu/<p>/reviews"), ("GET", "/reviews"),
        ("GET", "/vendors"), ("GET", "/vendors/<p>"), ("GET", "/vendors/<p>/queue"), ("GET", "/slots"), ("GET", "/favourites"),
        ("GET", "/stalls"), ("GET", "/dietary-tags"), ("GET", "/ai/status"), ("GET", "/media/menu/<p>"), ("GET", "/media/avatars/<p>"), ("POST", "/auth/login"), ("POST", "/auth/logout"),
        ("POST", "/auth/forgot-password"), ("POST", "/auth/register"),
        ("POST", "/auth/verify-email"), ("POST", "/auth/resend-verification"), ("POST", "/auth/reset-password"),
        # The second sign-in step: no session yet, a short-lived challenge token from /auth/login instead
        # (tested in test_campus_shield_mfa).
        ("POST", "/auth/mfa/challenge/send"), ("POST", "/auth/mfa/challenge/verify"),
        ("POST", "/auth/mfa/challenge/enroll/totp"), ("POST", "/auth/mfa/challenge/enroll/email"),
        ("POST", "/auth/mfa/challenge/enroll/confirm"),
        ("POST", "/payments/payhere/notify"),  # PayHere's server calls it; checked by its md5sig
        ("GET", "/notifications/stream"),  # signed in by a short-lived ticket in the URL (tested in test_notifications)
        ("GET", "/live"),  # same: a single-use ticket in the URL (tested in test_live_tracking)
        ("GET", "/campus/geo"),  # the campus outline, verified places and drop-off points (no personal data)
        ("GET", "/static/<p>"),  # Flask's built-in static folder (unused)
        ("GET", "/events"), ("GET", "/events/rules"),  # approved campus events only
        ("GET", "/events/<p>/image"),  # public once approved; otherwise the owner's or an admin's token is checked
        ("GET", "/promos"),  # cafeterias' live codes for the Home offers (no usage counts or limits)
        ("GET", "/ads/live"), ("GET", "/media/ads/<p>"),  # approved Explore ads only; others need the owner's or an admin's token
        ("GET", "/vendors/<p>/featured"), ("GET", "/media/featured/<p>"),  # a cafeteria's featured foods (public)
    }
    unlisted = _flask_paths(app) - covered - public
    assert not unlisted, f"routes missing from the role matrix: {sorted(unlisted)}"


# --------------------------------------------------- errors are JSON, not HTML
def test_errors_are_json_with_a_message(client, tokens):
    for res in (
        client.get("/api/no-such-route"),
        client.delete("/api/menu"),
        client.get("/api/menu/no-such-item"),
        client.post("/api/auth/login", json={"role": "customer", "identifier": "mira.demo@example.edu", "password": "wrong"}),
        client.post("/api/wallet/topup", json={"amount": -5}, headers=tokens["customer"]),
    ):
        assert res.status_code >= 400 and res.is_json
        assert isinstance(res.get_json().get("error"), str) and res.get_json()["error"]


# -------------------------------------------- writes persist, reads are fresh
def test_writes_through_the_api_persist_and_are_read_back(client, tokens, sql):
    cus, caf, cou, adm = (tokens[r] for r in ("customer", "cafeteria", "courier", "admin"))

    # Wallet top-up -> wallet_transactions row and new balance on the next GET.
    before = client.get("/api/wallet", headers=cus).get_json()["balance"]
    top = client.post("/api/wallet/topup", json={"amount": 500}, headers=cus)
    assert top.status_code in (200, 201), top.get_json()
    assert client.get("/api/wallet", headers=cus).get_json()["balance"] == before + 500
    assert float(sql("SELECT balance FROM wallets WHERE user_id='u_cus'")[0]["balance"]) == before + 500
    assert sql("SELECT COUNT(*) n FROM wallet_transactions WHERE user_id='u_cus' AND amount=500")[0]["n"] >= 1

    # Profile edit -> users row and /auth/me.
    assert client.patch("/api/auth/me", json={"phone": "0771234567"}, headers=cus).status_code == 200
    assert client.get("/api/auth/me", headers=cus).get_json()["phone"] == "0771234567"
    assert sql("SELECT phone FROM users WHERE id='u_cus'") == [{"phone": "0771234567"}]

    # Cafeteria stock edit -> menu_items row and the public menu.
    assert client.patch("/api/cafeteria/inventory/m_rice_curry", json={"stock": 7}, headers=caf).status_code == 200
    assert client.get("/api/menu/m_rice_curry").get_json()["stock"] == 7
    assert sql("SELECT stock FROM menu_items WHERE id='m_rice_curry'") == [{"stock": 7}]

    # Rider goes offline -> users.is_online and /courier/status.
    assert client.post("/api/courier/status", json={"online": False}, headers=cou).status_code == 200
    assert client.get("/api/courier/status", headers=cou).get_json() is False  # getOnline(): Promise<boolean>
    assert sql("SELECT is_online FROM users WHERE id='u_cou'") == [{"is_online": 0}]

    # Admin suspends a user -> users.status and /admin/users.
    assert client.post("/api/admin/users/u_cus_na/status", json={"status": "suspended"}, headers=adm).status_code == 200
    users = {u["id"]: u for u in client.get("/api/admin/users", headers=adm).get_json()}
    assert users["u_cus_na"]["status"] == "suspended"
    assert sql("SELECT status FROM users WHERE id='u_cus_na'") == [{"status": "suspended"}]

    # A change made straight in MariaDB (another user, phpMyAdmin) shows on the next read.
    sql("UPDATE vendors SET closes_at='7:30 PM' WHERE id='v_cc'")
    assert client.get("/api/vendors/v_cc").get_json()["closesAt"] == "7:30 PM"
    # ... but nothing past the 8:00 PM limit: a later stored time reads as 8:00 PM.
    sql("UPDATE vendors SET closes_at='9:30 PM' WHERE id='v_cc'")
    assert client.get("/api/vendors/v_cc").get_json()["closesAt"] == "8:00 PM"
