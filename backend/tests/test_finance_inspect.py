"""The read-only money report (backend/finance_inspect.py)."""
import pymysql
import pymysql.cursors
import pytest

import finance_inspect
from conftest import SERVER, TEST_DB


@pytest.fixture()
def ro_conn(fresh_db):
    conn = pymysql.connect(**SERVER, database=TEST_DB, charset="utf8mb4", autocommit=False,
                           cursorclass=pymysql.cursors.DictCursor)
    with conn.cursor() as cur:
        cur.execute("START TRANSACTION READ ONLY")
    yield conn
    conn.rollback()
    conn.close()


def test_report_covers_every_section_and_the_ledger_reconciles(ro_conn):
    data = finance_inspect.report(finance_inspect.ReadOnlyTx(ro_conn))
    assert data["reconcile"]["ok"] is True
    for key in ("balances", "cafeteria_balances", "commission_by_month", "vendor_rates", "open_orders_by_rate",
                "orders_by_money_model", "delivered_not_settled", "rider_jobs", "rider_withdrawals_pending",
                "test_payments", "settings"):
        assert key in data
    assert {r["money_model"] for r in data["orders_by_money_model"]} == {"v1"}
    assert not data["settings"]["commission_enabled"]


def test_the_report_session_cannot_write(ro_conn):
    with pytest.raises(pymysql.MySQLError):
        with ro_conn.cursor() as cur:
            cur.execute("UPDATE wallets SET balance = balance + 1")


def test_the_command_line_prints_json(fresh_db, monkeypatch, capsys):
    from config import Config

    for key, value in dict(DB_HOST=SERVER["host"], DB_PORT=SERVER["port"], DB_USER=SERVER["user"],
                           DB_PASSWORD=SERVER["password"], DB_NAME=TEST_DB).items():
        monkeypatch.setattr(Config, key, value)
    assert finance_inspect.main(["--json"]) == 0
    out = capsys.readouterr().out
    assert '"reconcile"' in out and '"ok": true' in out
