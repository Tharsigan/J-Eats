"""Read-only money report: what the database holds before any money change.

    cd backend
    python finance_inspect.py            # the database in backend/.env
    DB_NAME=j_eats_copy python finance_inspect.py
    python finance_inspect.py --json     # the same, as JSON

It opens a READ ONLY transaction, so it cannot change anything (the server
refuses any write), and it never prints secrets. Run it, keep the output, and
run it again after a change to compare. It reports:

  * every balance and whether it matches the ledger (finance.reconcile)
  * commission charged per cafeteria per month (history: never rewritten)
  * cafeterias owed money by J Eats, and those that owe J Eats
  * orders not finished yet, by the commission rate they were placed with
  * delivered orders the ledger has not settled
  * rider jobs by status and payout, and pending withdrawal requests
  * test (simulated) payments and top-ups, which are not real money
  * which orders follow which money model (v1 = before 0% commission)
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

import pymysql
import pymysql.cursors

sys.path.insert(0, str(Path(__file__).resolve().parent))

OPEN_STATUSES = ("placed", "accepted", "preparing", "ready", "out_for_delivery")


class ReadOnlyTx:
    """The query half of db.Tx, for finance.reconcile(); it has no execute()."""

    def __init__(self, conn):
        self.conn = conn

    def query(self, sql: str, params=None) -> list[dict]:
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    def query_one(self, sql: str, params=None) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None


def _columns(tx) -> set[tuple[str, str]]:
    rows = tx.query("SELECT TABLE_NAME AS t, COLUMN_NAME AS c FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE()")
    return {(r["t"].lower(), r["c"].lower()) for r in rows}


def report(tx) -> dict:
    import finance

    cols = _columns(tx)
    marks = ", ".join(["%s"] * len(OPEN_STATUSES))
    out: dict = {}

    out["reconcile"] = finance.reconcile(tx)
    out["balances"] = {
        "wallets": tx.query_one("SELECT COUNT(*) AS accounts, COALESCE(SUM(balance), 0) AS total FROM wallets"),
        "platform": (tx.query_one("SELECT balance FROM finance_accounts WHERE id = 'platform'") or {}).get("balance", 0),
        "cafeterias": tx.query_one(
            """SELECT COUNT(*) AS accounts, COALESCE(SUM(balance), 0) AS total,
                      COALESCE(SUM(IF(balance > 0, balance, 0)), 0) AS owed_by_jeats,
                      COALESCE(SUM(IF(balance < 0, -balance, 0)), 0) AS owed_to_jeats
               FROM finance_accounts WHERE kind = 'vendor'"""),
        "stalls": tx.query_one("SELECT COUNT(*) AS accounts, COALESCE(SUM(raised), 0) AS total FROM stalls"),
    }
    out["cafeteria_balances"] = tx.query(
        """SELECT f.vendor_id, v.name, f.balance,
                  CASE WHEN f.balance > 0 THEN 'J Eats owes the cafeteria'
                       WHEN f.balance < 0 THEN 'the cafeteria owes J Eats' ELSE 'settled' END AS meaning
           FROM finance_accounts f LEFT JOIN vendors v ON v.id = f.vendor_id
           WHERE f.kind = 'vendor' ORDER BY f.balance DESC""")
    out["commission_by_month"] = tx.query(
        """SELECT vendor_id, DATE_FORMAT(created_at, '%Y-%m') AS month,
                  SUM(IF(direction = 'credit', amount, -amount)) AS commission, COUNT(*) AS orders
           FROM financial_transactions WHERE account_type = 'platform' AND kind = 'platform_fee'
           GROUP BY vendor_id, month ORDER BY month, vendor_id""")
    out["vendor_rates"] = tx.query("SELECT id, name, commission_rate FROM vendors ORDER BY id")

    model = "money_model" if ("orders", "money_model") in cols else "'v1'"
    out["open_orders_by_rate"] = tx.query(
        f"""SELECT {model} AS money_model,
                  CASE WHEN commission_rate IS NULL THEN 'none recorded'
                       ELSE CONCAT(commission_rate + 0, '%%') END AS commission_rate,
                  payment_method, COUNT(*) AS orders, COALESCE(SUM(total), 0) AS value
           FROM orders WHERE status IN ({marks})
           GROUP BY 1, 2, payment_method ORDER BY 1, 2, payment_method""", OPEN_STATUSES)
    out["orders_by_money_model"] = tx.query(
        f"SELECT {model} AS money_model, COUNT(*) AS orders FROM orders GROUP BY 1 ORDER BY 1")
    out["delivered_not_settled"] = tx.query(
        """SELECT id, vendor_id, payment_method, total, commission_rate, updated_at FROM orders
           WHERE status = 'delivered' AND settled_at IS NULL ORDER BY id""") \
        if ("orders", "updated_at") in cols else tx.query(
        """SELECT id, vendor_id, payment_method, total, commission_rate FROM orders
           WHERE status = 'delivered' AND settled_at IS NULL ORDER BY id""")
    out["rider_jobs"] = tx.query(
        """SELECT status, payout, COUNT(*) AS jobs FROM courier_jobs GROUP BY status, payout ORDER BY status, payout""")
    out["rider_withdrawals_pending"] = tx.query_one(
        "SELECT COUNT(*) AS requests, COALESCE(SUM(amount), 0) AS total FROM payout_requests WHERE status = 'pending'")
    out["test_payments"] = tx.query(
        """SELECT purpose, status, COUNT(*) AS payments, COALESCE(SUM(amount), 0) AS amount,
                  COALESCE(SUM(refunded_amount), 0) AS refunded
           FROM payments WHERE provider = 'simulated' GROUP BY purpose, status ORDER BY purpose, status""")
    out["settings"] = tx.query_one(
        "SELECT delivery_fee, rider_payout"
        + (", commission_enabled" if ("platform_settings", "commission_enabled") in cols else "")
        + " FROM platform_settings WHERE id = 1")
    return out


def _plain(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _print_text(data: dict) -> None:
    rec = data["reconcile"]
    print(f"Ledger check: {'OK' if rec['ok'] else 'PROBLEMS'} ({rec['checked']} balances checked)")
    for p in rec["problems"]:
        print(f"  ! {p['check']}: {p['account']} {p['name'] or ''} balance {p['balance']} ledger {p['ledger']}")
    for title, key in (("Balances", "balances"), ("Settings", "settings"),
                       ("Pending rider withdrawals", "rider_withdrawals_pending")):
        print(f"\n{title}:")
        print(json.dumps(_plain(data[key]), indent=2))
    for title, key in (
        ("Cafeteria balances", "cafeteria_balances"),
        ("Commission charged by cafeteria and month (history)", "commission_by_month"),
        ("Cafeteria commission rates on file", "vendor_rates"),
        ("Orders by money model", "orders_by_money_model"),
        ("Unfinished orders by the commission rate they were placed with", "open_orders_by_rate"),
        ("Delivered orders the ledger has not settled", "delivered_not_settled"),
        ("Rider jobs by status and payout", "rider_jobs"),
        ("Test (simulated) payments: not real money", "test_payments"),
    ):
        rows = data[key]
        print(f"\n{title}: {len(rows) if rows else 'none'}")
        for row in rows or ():
            print("  " + "  ".join(f"{k}={v}" for k, v in _plain(row).items()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only J Eats money report. Changes nothing.")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)

    from config import Config

    try:
        conn = pymysql.connect(host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
                               password=Config.DB_PASSWORD, database=Config.DB_NAME, charset="utf8mb4",
                               cursorclass=pymysql.cursors.DictCursor, autocommit=False, connect_timeout=5)
    except pymysql.MySQLError as exc:
        print(f"ERROR: cannot connect to the database: {exc}", file=sys.stderr)
        return 1
    try:
        with conn.cursor() as cur:
            cur.execute("START TRANSACTION READ ONLY")
        data = report(ReadOnlyTx(conn))
    finally:
        conn.rollback()
        conn.close()
    if args.json:
        print(json.dumps(_plain(data), indent=2))
    else:
        print(f"Database: {Config.DB_NAME} on {Config.DB_HOST}:{Config.DB_PORT} (read only)\n")
        _print_text(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
