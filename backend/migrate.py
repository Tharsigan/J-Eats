"""Database migration runner for J Eats (MariaDB).

Applies the files in database/migrations/ that have not run yet, in number
order, and records each one in the `schema_migrations` table so it never runs
twice.

Usage (from the backend/ folder, with the same .env Flask uses):

    python migrate.py             # apply every pending migration
    python migrate.py --status    # list applied, failed and pending migrations
    python migrate.py --dry-run   # show what would run, change nothing

Target another database without editing .env:

    DB_NAME=j_eats_copy python migrate.py

Rules for migration files:

* Name: NNN_short_description.sql (three digits, lowercase words, underscores),
  e.g. 003_campus_locations.sql. Numbers must be unique and increase.
* Never edit a file after it has been applied anywhere; add a new one instead.
  The runner stores a checksum and refuses to continue if an applied file changed.
* MariaDB commits every CREATE/ALTER/DROP on its own, so a migration that fails
  half way cannot be fully rolled back. Write statements that are safe to run
  again (CREATE TABLE IF NOT EXISTS, ADD COLUMN IF NOT EXISTS, INSERT IGNORE ...),
  so a fixed file can simply be re-run.
* DELIMITER blocks (stored procedures, triggers) are not supported.
* Money guard (migrations from MONEY_GUARD_FROM on): a migration may not write
  to a money table (INSERT, UPDATE, DELETE, REPLACE or TRUNCATE on wallets,
  finance_accounts, financial_transactions, stalls, payments, payout_requests,
  vendor_settlements, wallet_transactions, journal_entries, or orders and
  courier_jobs). The runner refuses such a file before running it, and also
  compares every balance and ledger total before and after; any difference
  fails the migration. Money is only ever moved by an approved journal script,
  never by a schema migration.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pymysql
import pymysql.cursors

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "database" / "migrations"
FILENAME_RE = re.compile(r"^(\d{3})_([a-z0-9]+(?:_[a-z0-9]+)*)\.sql$")
LOCK_NAME = "j_eats_schema_migrations"
LOCK_TIMEOUT_S = 10
# Migrations from this number on may not change money (see the module docstring).
MONEY_GUARD_FROM = 13
MONEY_TABLES = ("wallets", "wallet_transactions", "finance_accounts", "financial_transactions", "journal_entries",
                "stalls", "payments", "payout_requests", "vendor_settlements", "orders", "courier_jobs")
_MONEY_WRITE_RE = re.compile(
    r"^\s*(?:insert(?:\s+ignore)?\s+into|replace\s+into|update|delete\s+from|truncate(?:\s+table)?)\s+`?(\w+)`?",
    re.IGNORECASE,
)
# (label, table, SQL) totals that must not move during a guarded migration.
_MONEY_CHECKS = (
    ("wallet balances", "wallets", "SELECT COUNT(*), COALESCE(SUM(balance), 0) FROM wallets"),
    ("cafeteria and platform balances", "finance_accounts",
     "SELECT COUNT(*), COALESCE(SUM(balance), 0) FROM finance_accounts"),
    ("stall totals", "stalls", "SELECT COUNT(*), COALESCE(SUM(raised), 0) FROM stalls"),
    ("ledger rows", "financial_transactions",
     "SELECT COUNT(*), COALESCE(SUM(IF(direction = 'credit', amount, -amount)), 0) FROM financial_transactions"),
    ("wallet transactions", "wallet_transactions",
     "SELECT COUNT(*), COALESCE(SUM(IF(type = 'credit', amount, -amount)), 0) FROM wallet_transactions"),
    ("order totals", "orders",
     "SELECT COUNT(*), COALESCE(SUM(total), 0) + COALESCE(SUM(delivery_fee), 0) + COALESCE(SUM(discount), 0) FROM orders"),
    ("commission snapshots", "orders", "SELECT COUNT(commission_rate), COALESCE(SUM(commission_rate), 0) FROM orders"),
    ("rider job payouts", "courier_jobs", "SELECT COUNT(*), COALESCE(SUM(payout), 0) FROM courier_jobs"),
    ("payments", "payments", "SELECT COUNT(*), COALESCE(SUM(amount), 0) + COALESCE(SUM(refunded_amount), 0) FROM payments"),
)

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
  version      INT UNSIGNED  NOT NULL PRIMARY KEY,
  name         VARCHAR(255)  NOT NULL,
  checksum     CHAR(64)      NOT NULL,
  status       ENUM('applied', 'failed') NOT NULL,
  error        TEXT          NULL,
  execution_ms INT UNSIGNED  NULL,
  applied_at   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
                             ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""


class MigrationError(Exception):
    """Something is wrong with the migration files or a migration failed."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path
    sql: str
    checksum: str


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    """Read every NNN_name.sql file, sorted by number. Rejects bad names and duplicates."""
    found: dict[int, Migration] = {}
    for path in sorted(directory.glob("*.sql")):
        m = FILENAME_RE.match(path.name)
        if not m:
            raise MigrationError(
                f"Bad migration file name {path.name!r}. Use NNN_short_description.sql, e.g. 003_campus_locations.sql."
            )
        version = int(m.group(1))
        if version in found:
            raise MigrationError(
                f"Two migrations share number {version:03d}: {found[version].path.name} and {path.name}. "
                "Give one of them the next free number."
            )
        raw = path.read_bytes()
        found[version] = Migration(version, path.name, path, raw.decode("utf-8"), hashlib.sha256(raw).hexdigest())
    return [found[v] for v in sorted(found)]


def split_statements(sql: str) -> list[str]:
    """Split a script on `;`, ignoring semicolons inside quotes and comments."""
    statements: list[str] = []
    buf: list[str] = []
    i, n = 0, len(sql)
    quote: str | None = None
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if quote:
            buf.append(ch)
            if ch == "\\" and quote != "`" and i + 1 < n:
                buf.append(nxt)
                i += 2
                continue
            if ch == quote:
                if nxt == quote:  # doubled quote '' inside a string
                    buf.append(nxt)
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            buf.append(ch)
        elif (ch == "-" and nxt == "-" and (i + 2 >= n or sql[i + 2] in " \t\r\n")) or ch == "#":
            end = sql.find("\n", i)
            i = n if end == -1 else end  # drop the comment, keep the newline
            continue
        elif ch == "/" and nxt == "*":
            end = sql.find("*/", i + 2)
            if end == -1:
                raise MigrationError("Unclosed /* comment in migration.")
            i = end + 2
            buf.append(" ")
            continue
        elif ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    if quote:
        raise MigrationError("Unclosed quote in migration.")
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def money_writes(statements: list[str]) -> list[str]:
    """The statements that would write to a money table (see MONEY_TABLES)."""
    found = []
    for stmt in statements:
        m = _MONEY_WRITE_RE.match(stmt)
        if m and m.group(1).lower() in MONEY_TABLES:
            found.append(stmt.split("\n", 1)[0][:120])
    return found


def money_snapshot(conn) -> dict[str, tuple]:
    """Counts and totals of every balance, ledger and money snapshot (missing tables are skipped)."""
    with conn.cursor() as cur:
        cur.execute("SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()")
        columns = {(t.lower(), c.lower()) for t, c in cur.fetchall()}
        tables = {t for t, _ in columns}
        out: dict[str, tuple] = {}
        for label, table, sql in _MONEY_CHECKS:
            if table not in tables:
                continue
            if label == "commission snapshots" and ("orders", "commission_rate") not in columns:
                continue
            if label == "payments" and ("payments", "refunded_amount") not in columns:
                continue
            cur.execute(sql)
            count, total = cur.fetchone()
            out[label] = (int(count), str(total))
    return out


def _ensure_table(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(CREATE_TABLE)
    conn.commit()


def _table_exists(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("SHOW TABLES LIKE 'schema_migrations'")
        return cur.fetchone() is not None


def _recorded(conn) -> dict[int, dict]:
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute("SELECT version, name, checksum, status, error, applied_at FROM schema_migrations")
        return {row["version"]: row for row in cur.fetchall()}


def _record(conn, mig: Migration, status: str, error: str | None, ms: int) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO schema_migrations (version, name, checksum, status, error, execution_ms)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON DUPLICATE KEY UPDATE name = VALUES(name), checksum = VALUES(checksum),
                 status = VALUES(status), error = VALUES(error), execution_ms = VALUES(execution_ms),
                 applied_at = CURRENT_TIMESTAMP""",
            (mig.version, mig.name, mig.checksum, status, error, ms),
        )
    conn.commit()


def plan(conn, migrations: list[Migration], *, read_only: bool = False) -> tuple[list[Migration], dict[int, dict]]:
    """Return (pending migrations, recorded rows). Raises if an applied file was edited or removed.

    read_only=True (--status, --dry-run) never creates schema_migrations.
    """
    if read_only and not _table_exists(conn):
        recorded = {}
    else:
        _ensure_table(conn)
        recorded = _recorded(conn)
    by_version = {m.version: m for m in migrations}
    for version, row in recorded.items():
        if row["status"] != "applied":
            continue
        mig = by_version.get(version)
        if mig is None:
            raise MigrationError(
                f"Migration {version:03d} ({row['name']}) is recorded as applied but its file is missing. "
                "Restore the file; never delete applied migrations."
            )
        if mig.checksum != row["checksum"]:
            raise MigrationError(
                f"{mig.name} was changed after it was applied (checksum differs). "
                "Put the change in a new migration file and restore the original."
            )
    pending = [m for m in migrations if recorded.get(m.version, {}).get("status") != "applied"]
    return pending, recorded


def _require_baseline(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("SHOW TABLES LIKE 'users'")
        if cur.fetchone() is None:
            raise MigrationError(
                "This database has no J Eats tables. Import database/schema.sql (and seed.sql) first, then run migrations."
            )


def _lock(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT GET_LOCK(%s, %s)", (LOCK_NAME, LOCK_TIMEOUT_S))
        if cur.fetchone()[0] != 1:
            raise MigrationError("Another migration run is in progress on this database. Try again when it finishes.")


def _unlock(conn) -> None:
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT RELEASE_LOCK(%s)", (LOCK_NAME,))
    except pymysql.MySQLError:
        pass


def apply_pending(conn, migrations: list[Migration] | None = None, *, log=print) -> list[Migration]:
    """Apply every pending migration in order. Stops at the first failure.

    Returns the migrations applied in this run. On failure the migration is
    recorded with status 'failed' and its error, and MigrationError is raised.
    """
    migrations = discover() if migrations is None else migrations
    _require_baseline(conn)
    _lock(conn)
    try:
        pending, _ = plan(conn, migrations)
        done: list[Migration] = []
        for mig in pending:
            log(f"Applying {mig.name} ...")
            started = time.monotonic()
            statements = split_statements(mig.sql)
            guarded = mig.version >= MONEY_GUARD_FROM
            if guarded and (writes := money_writes(statements)):
                msg = ("writes to a money table, which a migration may not do: " + "; ".join(writes)
                       + ". Move money only through an approved journal script.")
                _record(conn, mig, "failed", msg, 0)
                raise MigrationError(f"{mig.name} {msg} Nothing in it was run.")
            before = money_snapshot(conn) if guarded else None
            try:
                conn.begin()
                with conn.cursor() as cur:
                    for stmt in statements:
                        cur.execute(stmt)
                if guarded:
                    after = money_snapshot(conn)
                    moved = [k for k in before if before[k] != after.get(k)]
                    if moved:
                        raise MigrationError(f"it changed money totals ({', '.join(moved)}); a migration may not move money")
                conn.commit()
            except Exception as exc:
                conn.rollback()
                ms = int((time.monotonic() - started) * 1000)
                _record(conn, mig, "failed", str(exc), ms)
                raise MigrationError(
                    f"{mig.name} failed: {exc}\n"
                    "Nothing after it was run. Statements in it that ran before the error may already be applied "
                    "(MariaDB commits CREATE/ALTER immediately). Fix the file and run migrate.py again."
                ) from exc
            ms = int((time.monotonic() - started) * 1000)
            _record(conn, mig, "applied", None, ms)
            log(f"  applied in {ms} ms")
            done.append(mig)
        return done
    finally:
        _unlock(conn)


def connect(cfg=None):
    if cfg is None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from config import Config as cfg  # noqa: N813  (reads backend/.env)
    return pymysql.connect(
        host=cfg.DB_HOST,
        port=cfg.DB_PORT,
        user=cfg.DB_USER,
        password=cfg.DB_PASSWORD,
        database=cfg.DB_NAME,
        charset="utf8mb4",
        autocommit=False,
        connect_timeout=5,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply pending J Eats database migrations.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--status", action="store_true", help="list applied, failed and pending migrations")
    group.add_argument("--dry-run", action="store_true", help="show what would run without changing anything")
    args = parser.parse_args(argv)

    try:
        migrations = discover()
        from config import Config

        print(f"Database: {Config.DB_NAME} on {Config.DB_HOST}:{Config.DB_PORT}")
        conn = connect(Config)
    except MigrationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except pymysql.MySQLError as exc:
        print(f"ERROR: cannot connect to the database: {exc}", file=sys.stderr)
        return 1

    try:
        if args.status or args.dry_run:
            pending, recorded = plan(conn, migrations, read_only=True)
            if args.status:
                for mig in migrations:
                    row = recorded.get(mig.version)
                    state = row["status"] if row else "pending"
                    when = f"  {row['applied_at']}" if row else ""
                    print(f"  {state:8} {mig.name}{when}")
                    if row and row["status"] == "failed":
                        print(f"           error: {row['error']}")
            print(f"{len(pending)} pending migration(s){': ' if pending else '.'}{', '.join(m.name for m in pending)}")
            return 0
        done = apply_pending(conn, migrations)
        print(f"Done. {len(done)} migration(s) applied." if done else "Database is up to date. Nothing to apply.")
        return 0
    except MigrationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
