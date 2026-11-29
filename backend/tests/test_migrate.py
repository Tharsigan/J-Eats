"""The migration runner (backend/migrate.py) against a real MariaDB server."""
import os
import subprocess
import sys

import pymysql
import pytest

import migrate
from conftest import BACKEND, SERVER, TEST_DB

SCRATCH_DB = f"{TEST_DB}_migrate"


@pytest.fixture()
def scratch():
    """An empty scratch database with just enough tables to count as a J Eats baseline."""
    admin = pymysql.connect(**SERVER, autocommit=True)
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
        cur.execute(f"CREATE DATABASE `{SCRATCH_DB}`")
    conn = pymysql.connect(**SERVER, database=SCRATCH_DB, charset="utf8mb4", autocommit=False)
    with conn.cursor() as cur:
        cur.execute("CREATE TABLE users (id VARCHAR(40) PRIMARY KEY)")
    conn.commit()
    yield conn
    conn.close()
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
    admin.close()


def rows(conn, sql, params=None):
    conn.commit()  # end any snapshot so we see the latest data
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def write(tmp_path, name, sql):
    (tmp_path / name).write_text(sql, encoding="utf-8")


def test_applies_in_order_and_only_once(scratch, tmp_path):
    write(tmp_path, "002_second.sql", "INSERT INTO steps (n) VALUES (2);")
    write(tmp_path, "001_first.sql", "CREATE TABLE steps (n INT);\nINSERT INTO steps (n) VALUES (1);")
    write(tmp_path, "010_tenth.sql", "INSERT INTO steps (n) VALUES (10);")

    done = migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)
    assert [m.name for m in done] == ["001_first.sql", "002_second.sql", "010_tenth.sql"]
    assert [r["n"] for r in rows(scratch, "SELECT n FROM steps")] == [1, 2, 10]

    recorded = rows(scratch, "SELECT version, name, status, error FROM schema_migrations ORDER BY version")
    assert [(r["version"], r["status"], r["error"]) for r in recorded] == [
        (1, "applied", None), (2, "applied", None), (10, "applied", None)
    ]

    # A second run does nothing and does not duplicate rows.
    assert migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None) == []
    assert len(rows(scratch, "SELECT n FROM steps")) == 3

    # A new file added later is the only one that runs.
    write(tmp_path, "011_eleventh.sql", "INSERT INTO steps (n) VALUES (11);")
    done = migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)
    assert [m.version for m in done] == [11]


def test_failure_is_recorded_stops_the_run_and_can_be_retried(scratch, tmp_path):
    write(tmp_path, "001_ok.sql", "CREATE TABLE things (n INT);")
    write(tmp_path, "002_broken.sql", "INSERT INTO things (n) VALUES (1);\nINSERT INTO no_such_table VALUES (1);")
    write(tmp_path, "003_after.sql", "INSERT INTO things (n) VALUES (3);")

    with pytest.raises(migrate.MigrationError, match="002_broken.sql failed"):
        migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)

    recorded = {r["version"]: r for r in rows(scratch, "SELECT * FROM schema_migrations")}
    assert recorded[1]["status"] == "applied"
    assert recorded[2]["status"] == "failed"
    assert "no_such_table" in recorded[2]["error"]
    assert 3 not in recorded, "nothing after a failed migration may run"
    # The data change before the error was rolled back (no DDL ran in that file).
    assert rows(scratch, "SELECT n FROM things") == []

    # Fix the file and run again: the failed one and the rest are applied.
    write(tmp_path, "002_broken.sql", "INSERT INTO things (n) VALUES (2);")
    done = migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)
    assert [m.version for m in done] == [2, 3]
    assert [r["n"] for r in rows(scratch, "SELECT n FROM things ORDER BY n")] == [2, 3]
    statuses = rows(scratch, "SELECT status, error FROM schema_migrations WHERE version = 2")
    assert statuses == [{"status": "applied", "error": None}]


def test_duplicate_numbers_are_refused(tmp_path):
    write(tmp_path, "001_a.sql", "SELECT 1;")
    write(tmp_path, "001_b.sql", "SELECT 1;")
    with pytest.raises(migrate.MigrationError, match="share number 001"):
        migrate.discover(tmp_path)


@pytest.mark.parametrize("name", ["1_short.sql", "004-Dashes.sql", "005_UPPER.sql", "notes.sql"])
def test_badly_named_files_are_refused(tmp_path, name):
    write(tmp_path, name, "SELECT 1;")
    with pytest.raises(migrate.MigrationError, match="Bad migration file name"):
        migrate.discover(tmp_path)


def test_non_sql_files_are_ignored(tmp_path):
    write(tmp_path, "README.md", "# notes")
    write(tmp_path, "001_a.sql", "SELECT 1;")
    assert [m.name for m in migrate.discover(tmp_path)] == ["001_a.sql"]


def test_editing_an_applied_migration_is_refused(scratch, tmp_path):
    write(tmp_path, "001_a.sql", "CREATE TABLE a (n INT);")
    migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)
    write(tmp_path, "001_a.sql", "CREATE TABLE a (n INT, m INT);")
    write(tmp_path, "002_b.sql", "CREATE TABLE b (n INT);")
    with pytest.raises(migrate.MigrationError, match="changed after it was applied"):
        migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)
    assert rows(scratch, "SHOW TABLES LIKE 'b'") == []


def test_deleting_an_applied_migration_is_refused(scratch, tmp_path):
    write(tmp_path, "001_a.sql", "CREATE TABLE a (n INT);")
    migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)
    (tmp_path / "001_a.sql").unlink()
    with pytest.raises(migrate.MigrationError, match="file is missing"):
        migrate.apply_pending(scratch, migrate.discover(tmp_path), log=lambda _m: None)


def test_refuses_a_database_without_the_baseline_schema(tmp_path):
    admin = pymysql.connect(**SERVER, autocommit=True)
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
        cur.execute(f"CREATE DATABASE `{SCRATCH_DB}`")
    conn = pymysql.connect(**SERVER, database=SCRATCH_DB, autocommit=False)
    try:
        write(tmp_path, "001_a.sql", "CREATE TABLE a (n INT);")
        with pytest.raises(migrate.MigrationError, match="Import database/schema.sql"):
            migrate.apply_pending(conn, migrate.discover(tmp_path), log=lambda _m: None)
    finally:
        conn.close()
        with admin.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
        admin.close()


def test_split_statements_ignores_semicolons_in_strings_and_comments():
    sql = """
    -- a comment; with a semicolon
    INSERT INTO t VALUES ('a;b', "c;d", 'it''s; fine', 'back\\'slash;');
    /* block; comment */ UPDATE t SET x = 1;
    # hash comment;
    SELECT `odd;name` FROM t
    """
    assert migrate.split_statements(sql) == [
        "INSERT INTO t VALUES ('a;b', \"c;d\", 'it''s; fine', 'back\\'slash;')",
        "UPDATE t SET x = 1",
        "SELECT `odd;name` FROM t",
    ]


def test_repository_migrations_are_well_formed():
    names = [m.name for m in migrate.discover()]
    assert names[:3] == [
        "001_menu_tags_featured_rider_online.sql",
        "002_demo_menu_tags.sql",
        "003_campus_locations.sql",
    ]
    assert [m.version for m in migrate.discover()] == sorted({m.version for m in migrate.discover()})


def test_repository_migrations_are_recorded_and_rerun_is_a_no_op(fresh_db, sql):
    recorded = sql("SELECT version, status FROM schema_migrations ORDER BY version")
    assert [(r["version"], r["status"]) for r in recorded] == [(m.version, "applied") for m in migrate.discover()]

    conn = pymysql.connect(**SERVER, database=TEST_DB, charset="utf8mb4", autocommit=False)
    try:
        assert migrate.apply_pending(conn, log=lambda _m: None) == []
    finally:
        conn.close()

    # Re-running 001 and 002 on a database that already has their columns and
    # tags (like an existing j_eats) is harmless: nothing changes.
    assert sql("SELECT tag, featured FROM menu_items WHERE id = 'm_kottu'") == [{"tag": "Student pick", "featured": 1}]
    locations = sql("SELECT id, vendor_id FROM campus_locations ORDER BY sort_order")
    assert [r["id"] for r in locations] == ["p1", "p2", "p3", "g2", "p4", "lp", "p5", "fm", "bl", "ss", "gb"]
    assert {r["id"]: r["vendor_id"] for r in locations if r["vendor_id"]} == {
        "p1": "v_cc", "p2": "v_fc", "bl": "v_bl", "ss": "v_ss", "gb": "v_gb"
    }


def _cli(*args):
    env = {
        **os.environ,
        "DB_HOST": SERVER["host"], "DB_PORT": str(SERVER["port"]), "DB_USER": SERVER["user"],
        "DB_PASSWORD": SERVER["password"], "DB_NAME": TEST_DB,
    }
    return subprocess.run([sys.executable, "migrate.py", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True, timeout=60)


def test_command_line_status_and_run(fresh_db):
    status = _cli("--status")
    assert status.returncode == 0, status.stderr
    assert f"Database: {TEST_DB}" in status.stdout
    assert "applied  003_campus_locations.sql" in status.stdout
    assert "0 pending migration(s)." in status.stdout

    run = _cli()
    assert run.returncode == 0, run.stderr
    assert "Database is up to date" in run.stdout


def test_command_line_reports_connection_errors_without_a_traceback():
    env = {**os.environ, "DB_HOST": "127.0.0.1", "DB_PORT": "1", "DB_NAME": TEST_DB}
    res = subprocess.run([sys.executable, "migrate.py", "--status"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=60)
    assert res.returncode == 1
    assert "cannot connect to the database" in res.stderr
    assert "Traceback" not in res.stderr


def test_status_and_dry_run_change_nothing(scratch, tmp_path):
    write(tmp_path, "001_a.sql", "CREATE TABLE a (n INT);")
    pending, recorded = migrate.plan(scratch, migrate.discover(tmp_path), read_only=True)
    assert [m.name for m in pending] == ["001_a.sql"] and recorded == {}
    assert rows(scratch, "SHOW TABLES LIKE 'schema_migrations'") == []
    assert rows(scratch, "SHOW TABLES LIKE 'a'") == []
