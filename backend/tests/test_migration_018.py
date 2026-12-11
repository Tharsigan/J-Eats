"""Migration 018: the schema for the approved payment rules (plan v4.2, Phase 1).

018 only adds structure. These tests check that it:
* writes no money table and leaves every balance and ledger total as it was;
* can be run again without changing anything (test 13b);
* keeps every customer's rider-fee hold the same to the cent once the hold reads the new
  per-order column with a fallback for older orders (test 13a);
* enforces the new rules in the database: one open top-up code per customer, a staff name on
  every counter confirmation, a consistent reversal, a cafeteria payer only with a cafeteria,
  and sane top-up limits.
"""
from datetime import timedelta

import pymysql
import pytest

import migrate
import rider_fee
from common import utcnow
from conftest import SERVER, TEST_DB
from test_rider_cash_fee import body, set_wallet

# A refused row: a duplicate key is an IntegrityError, a failed CHECK or a missing NOT NULL an OperationalError.
REFUSED = (pymysql.err.IntegrityError, pymysql.err.OperationalError)
MIGRATION = "018_guarantee_topups_compensation.sql"
CLAIM_NOTE = "Cancelled after the rider accepted; the customer's wallet did not cover the fee."

# The hold as Phase 3 will compute it: the amount saved on the order, or for older orders (NULL)
# today's rule, which is the fee on cash delivery orders only. Every other condition is unchanged.
NEW_RESERVED_SQL = """
    SELECT COALESCE(SUM(COALESCE(o.rider_fee_guarantee, IF(o.payment_method = 'cash', o.delivery_fee, 0))), 0) AS n
      FROM orders o
     WHERE o.customer_id = %s AND o.money_model = 'v2' AND o.fulfillment = 'delivery'
       AND o.status <> 'cancelled'
       AND COALESCE(o.rider_fee_guarantee, IF(o.payment_method = 'cash', o.delivery_fee, 0)) > 0
       AND NOT EXISTS (SELECT 1 FROM rider_fee_claims c WHERE c.order_id = o.id AND c.status <> 'open')
       AND (o.rider_fee_hold_until IS NULL OR o.rider_fee_hold_until > %s
            OR EXISTS (SELECT 1 FROM rider_fee_claims c WHERE c.order_id = o.id AND c.status = 'open'))
"""


def _migration():
    found = [m for m in migrate.discover() if m.name == MIGRATION]
    assert found, f"{MIGRATION} is missing"
    return found[0]


def _conn():
    return pymysql.connect(**SERVER, database=TEST_DB, charset="utf8mb4", autocommit=False)


def _rerun_018():
    """Run every statement of 018 again on the already-migrated test database."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            for stmt in migrate.split_statements(_migration().sql):
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()


def _snapshot():
    conn = _conn()
    try:
        return migrate.money_snapshot(conn)
    finally:
        conn.close()


def test_018_writes_no_money_table():
    mig = _migration()
    assert mig.version >= migrate.MONEY_GUARD_FROM
    assert migrate.money_writes(migrate.split_statements(mig.sql)) == []


def test_018_adds_its_columns_with_safe_defaults(fresh_db, sql):
    cols = {(r["TABLE_NAME"], r["COLUMN_NAME"]): r for r in sql(
        "SELECT TABLE_NAME, COLUMN_NAME, IS_NULLABLE, COLUMN_DEFAULT FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = %s", (TEST_DB,))}
    for table, col in [("orders", "rider_fee_guarantee"), ("orders", "cod_verify_by"), ("orders", "kitchen_accept_by"),
                       ("vendors", "accepts_cash_topups"), ("rider_fee_claims", "origin"),
                       ("rider_fee_claims", "payer_type"), ("rider_fee_claims", "payer_vendor_id"),
                       ("cancellation_settlements", "rider_status"), ("vendor_settlements", "direction"),
                       ("refunds", "settled_via"), ("platform_settings", "counter_topup_daily_max"),
                       ("checkout_requests", "idempotency_key"), ("counter_topup_requests", "open_code"),
                       ("counter_topup_confirmations", "staff_name")]:
        assert (table, col) in cols, f"{table}.{col} missing"
    assert cols[("counter_topup_confirmations", "staff_name")]["IS_NULLABLE"] == "NO"
    assert cols[("counter_topup_confirmations", "verified_by")]["IS_NULLABLE"] == "NO"

    # Existing data keeps its meaning: no order has a saved guarantee or deadline, no cafeteria takes
    # top-ups until an admin allows it, and every existing settlement is a payout to a cafeteria.
    assert sql("SELECT COUNT(*) n FROM orders WHERE rider_fee_guarantee IS NOT NULL OR cod_verify_by IS NOT NULL "
               "OR kitchen_accept_by IS NOT NULL")[0]["n"] == 0
    assert sql("SELECT COUNT(*) n FROM vendors WHERE accepts_cash_topups")[0]["n"] == 0
    assert sql("SELECT COUNT(*) n FROM vendor_settlements WHERE direction <> 'to_vendor'")[0]["n"] == 0
    s = sql("SELECT counter_topup_min a, counter_topup_max b, counter_topup_daily_max c FROM platform_settings")[0]
    assert (float(s["a"]), float(s["b"]), float(s["c"])) == (20.0, 5000.0, 10000.0)


def test_018_runs_again_without_changing_anything(fresh_db, sql):
    before = _snapshot()
    schema = sql("SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT "
                 "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = %s ORDER BY 1, 2", (TEST_DB,))
    _rerun_018()
    assert _snapshot() == before
    assert sql("SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT "
               "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = %s ORDER BY 1, 2", (TEST_DB,)) == schema
    # The runner itself still finds nothing to do.
    conn = _conn()
    try:
        assert migrate.apply_pending(conn, log=lambda _m: None) == []
    finally:
        conn.close()


def test_018_marks_earlier_cancellation_claims_and_rider_outcomes(client, admin_headers, customer_headers, sql):
    set_wallet(client, admin_headers, sql, "u_cus", 5000)
    ids = [client.post("/api/orders", json=body(), headers=customer_headers).get_json()["orders"][0]["id"]
           for _ in range(3)]
    now = utcnow().replace(microsecond=0)
    for i, (note, oid) in enumerate([(CLAIM_NOTE, ids[0]), ("The customer didn't pay the rider.", ids[1])]):
        sql("INSERT INTO rider_fee_claims (id, order_id, courier_id, customer_id, amount, note, status, created_at) "
            "VALUES (%s, %s, 'u_cou', 'u_cus', 20, %s, 'open', %s)", (f"rfc_t{i}", oid, note, now))
    for oid, paid, payer in [(ids[0], 0, "customer"), (ids[1], 20, "customer"), (ids[2], 0, "none")]:
        sql("INSERT INTO cancellation_settlements (order_id, stage, rider_committed, fault, cancelled_role, food_total, "
            "food_paid, rider_fee, rider_paid, rider_payer, created_at) "
            "VALUES (%s, 'accepted', %s, 'customer', 'customer', 0, 0, %s, %s, %s, %s)",
            (oid, payer != "none", 20 if payer != "none" else 0, paid, payer, now))

    before = _snapshot()
    _rerun_018()
    assert _snapshot() == before
    assert {r["id"]: r["origin"] for r in sql("SELECT id, origin FROM rider_fee_claims WHERE id LIKE 'rfc_t%%'")} == {
        "rfc_t0": "cancellation", "rfc_t1": "unpaid_cash"}
    status = {r["order_id"]: r["rider_status"] for r in sql("SELECT order_id, rider_status FROM cancellation_settlements")}
    assert status == {ids[0]: "claim", ids[1]: "paid", ids[2]: "none"}
    # A claim's payer is the customer by default, and nothing else changed on it.
    assert {r["payer_type"] for r in sql("SELECT payer_type FROM rider_fee_claims")} == {"customer"}
    _rerun_018()  # and again: still the same
    assert {r["order_id"]: r["rider_status"] for r in sql("SELECT order_id, rider_status FROM cancellation_settlements")} == status


def test_holds_are_identical_to_the_cent_without_a_backfill(client, admin_headers, customer_headers, sql):
    """Test 13a: every kind of order, three points in time, the old and the new hold must agree."""
    set_wallet(client, admin_headers, sql, "u_cus", 20000)
    kinds = ["cash_active", "cash_delivered_recent", "cash_delivered_old", "cash_open_claim", "cash_approved_claim",
             "cash_rejected_claim", "cash_cancelled", "card_delivery", "wallet_delivery", "v1_cash", "pickup_cash",
             "cash_old_open_claim"]
    ids = {}
    for k in kinds:
        res = client.post("/api/orders", json=body(item="m_rice_curry"), headers=customer_headers)
        assert res.status_code == 201, res.get_json()
        ids[k] = res.get_json()["orders"][0]["id"]
    now = utcnow().replace(microsecond=0)
    fee = float(sql("SELECT delivery_fee FROM orders WHERE id=%s", (ids["cash_active"],))[0]["delivery_fee"])
    assert fee > 0

    def setv(k, **cols):
        sets = ", ".join(f"{c} = %s" for c in cols)
        sql(f"UPDATE orders SET {sets} WHERE id = %s", (*cols.values(), ids[k]))

    for k in kinds:
        setv(k, payment_method="cash", money_model="v2")
    setv("cash_delivered_recent", status="delivered", rider_fee_hold_until=now + timedelta(hours=23))
    setv("cash_delivered_old", status="delivered", rider_fee_hold_until=now - timedelta(hours=1))
    setv("cash_old_open_claim", status="delivered", rider_fee_hold_until=now - timedelta(hours=1))
    setv("cash_cancelled", status="cancelled")
    setv("card_delivery", payment_method="card")
    setv("wallet_delivery", payment_method="wallet")
    setv("v1_cash", money_model="v1")
    setv("pickup_cash", fulfillment="pickup", delivery_fee=0, fee_normal=None, fee_rain_surcharge=None)
    for i, (k, st) in enumerate([("cash_open_claim", "open"), ("cash_approved_claim", "approved"),
                                 ("cash_rejected_claim", "rejected"), ("cash_old_open_claim", "open")]):
        sql("INSERT INTO rider_fee_claims (id, order_id, courier_id, customer_id, amount, note, status, created_at) "
            "VALUES (%s, %s, 'u_cou', 'u_cus', %s, 'test', %s, %s)", (f"rfc_h{i}", ids[k], fee, st, now))

    assert sql("SELECT COUNT(*) n FROM orders WHERE rider_fee_guarantee IS NOT NULL")[0]["n"] == 0
    customers = [r["id"] for r in sql("SELECT id FROM users WHERE role = 'customer'")]
    conn = _conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            def q(text, params):
                cur.execute(text, params)
                return cur.fetchone()
            checked = 0
            for at in (now, now + timedelta(hours=23), now + timedelta(hours=25)):
                for cid in customers:
                    old = rider_fee.reserved(q, cid, at)
                    new = rider_fee.finance.dec(q(NEW_RESERVED_SQL, (cid, at))["n"])
                    assert old == new, (cid, at, old, new)
                    checked += 1
            # The fixture really exercises the hold: active, recent delivery and the two open claims;
            # approved and rejected claims, cancelled, card, wallet, v1 and pickup hold nothing.
            cur.execute(rider_fee._RESERVED_SQL, ("u_cus", now))
            assert float(cur.fetchone()["n"]) == 4 * fee
        assert checked == 3 * len(customers)
    finally:
        conn.close()


def _insert(sql, table, **cols):
    sql(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", tuple(cols.values()))


def _request(sql, rid, customer="u_cus", code="123456", status="open"):
    now = utcnow().replace(microsecond=0)
    _insert(sql, "counter_topup_requests", id=rid, customer_id=customer, code=code, amount=500, status=status,
            created_at=now, expires_at=now + timedelta(minutes=15))


def test_only_one_open_top_up_code_per_customer_and_codes_unique_while_open(fresh_db, sql):
    _request(sql, "ctr1", code="111111")
    with pytest.raises(REFUSED):
        _request(sql, "ctr2", code="222222")  # a second open code for the same customer
    with pytest.raises(REFUSED):
        _request(sql, "ctr3", customer="u_cus_ac", code="111111")  # the same open code for someone else
    sql("UPDATE counter_topup_requests SET status = 'used' WHERE id = 'ctr1'")
    _request(sql, "ctr4", code="111111")  # once used, the customer and the code are free again
    with pytest.raises(REFUSED):
        _request(sql, "ctr6", code="444444")  # ctr4 is open again for this customer
    with pytest.raises(REFUSED):  # CHECK: a positive amount
        now = utcnow()
        _insert(sql, "counter_topup_requests", id="ctr7", customer_id="u_cus_ac", code="555555", amount=0,
                status="used", created_at=now, expires_at=now + timedelta(minutes=5))


def test_a_counter_confirmation_needs_a_staff_name_and_a_consistent_reversal(fresh_db, sql):
    _request(sql, "ctr1", status="used")
    now = utcnow().replace(microsecond=0)
    _insert(sql, "payments", id="pay_t1", ref="JE-T1", user_id="u_cus", purpose="topup", provider="cafeteria",
            amount=500, status="paid", created_at=now, updated_at=now)
    vendor = sql("SELECT id FROM vendors ORDER BY id LIMIT 1")[0]["id"]
    caf_user = sql("SELECT id FROM users WHERE role = 'cafeteria' ORDER BY id LIMIT 1")[0]["id"]
    row = dict(request_id="ctr1", payment_id="pay_t1", customer_id="u_cus", vendor_id=vendor, verified_by=caf_user,
               receipt_ref="R-1", amount=500, confirmed_at=now)
    with pytest.raises(REFUSED):
        _insert(sql, "counter_topup_confirmations", **row)  # no staff name
    for blank in (" ", " a "):
        with pytest.raises(REFUSED):
            _insert(sql, "counter_topup_confirmations", **row, staff_name=blank)
    with pytest.raises(REFUSED):
        _insert(sql, "counter_topup_confirmations", **row, staff_name="Nimal", reversed_at=now)  # reversal with no admin
    _insert(sql, "counter_topup_confirmations", **row, staff_name="Nimal")
    with pytest.raises(REFUSED):  # one confirmation per payment
        _insert(sql, "counter_topup_confirmations", **{**row, "request_id": "ctr1"}, staff_name="Nimal")
    sql("UPDATE counter_topup_confirmations SET reversed_at = %s, reversed_by = 'u_adm', reversal_reason = 'test' "
        "WHERE request_id = 'ctr1'", (now,))


def test_a_cafeteria_payer_needs_a_cafeteria_and_top_up_limits_stay_ordered(fresh_db, sql):
    sql("UPDATE platform_settings SET counter_topup_daily_max = 12000")
    for bad in ("counter_topup_min = 0", "counter_topup_min = 6000", "counter_topup_daily_max = 4000"):
        with pytest.raises(REFUSED):
            sql(f"UPDATE platform_settings SET {bad}")
    assert float(sql("SELECT counter_topup_daily_max d FROM platform_settings")[0]["d"]) == 12000

    now = utcnow().replace(microsecond=0)
    claim = dict(order_id="JE-1042", courier_id="u_cou", customer_id="u_cus", amount=20, status="open", created_at=now)
    with pytest.raises(REFUSED):
        _insert(sql, "rider_fee_claims", id="rfc_p1", payer_type="cafeteria", **claim)  # which cafeteria?
    with pytest.raises(REFUSED):
        _insert(sql, "rider_fee_claims", id="rfc_p2", payer_vendor_id="v_cc", **claim)  # a cafeteria, but customer pays
    _insert(sql, "rider_fee_claims", id="rfc_p3", payer_type="cafeteria", payer_vendor_id="v_cc", origin="cancellation",
            reason="Kitchen closed early", selected_by="u_adm", **claim)
