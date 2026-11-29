"""Date filters, paging and CSV export shared by the admin lists and dashboards.

Date filters (all optional):
    ?range=today|week|month|all       today, the last 7 or 30 days (campus time), or everything
    ?from=yyyy-mm-dd&to=yyyy-mm-dd    campus dates, both included; either end can be left out
`from` / `to` win over `range`.

Paging (lists keep answering a plain JSON array, so the pages that read them
don't change):
    ?limit=50&offset=100              header X-Total-Count is the number of matching rows,
                                      X-Next-Offset the offset of the next page (absent on the last)

CSV:
    ?format=csv                       the same rows as a spreadsheet download, every matching
                                      row (up to CSV_MAX), ignoring limit and offset
"""
import csv
import io
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from flask import Response, jsonify, request

from common import local_now

RANGES = ("today", "week", "month", "all")
CSV_MAX = 50_000
MAX_LIMIT = 500


class BadFilter(ValueError):
    """A filter the caller got wrong (the routes answer 400 with its message)."""


@dataclass
class Period:
    start: datetime | None  # naive UTC, included
    end: datetime | None    # naive UTC, excluded
    first_day: date | None  # campus dates, both included
    last_day: date

    def json(self) -> dict:
        return {"from": self.first_day.isoformat() if self.first_day else None, "to": self.last_day.isoformat()}

    def where(self, column: str) -> tuple[str, tuple]:
        """SQL conditions (joined with AND, or "1=1") and params for `column` inside the period."""
        parts, params = [], []
        if self.start is not None:
            parts.append(f"{column} >= %s")
            params.append(self.start)
        if self.end is not None:
            parts.append(f"{column} < %s")
            params.append(self.end)
        return (" AND ".join(parts) or "1=1"), tuple(params)


def _utc(day: date) -> datetime:
    tz = local_now().tzinfo
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)


def _day(value: str, name: str) -> date:
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        raise BadFilter(f"{name} must be a date like 2026-01-31.")


def period(default: str = "all", args=None) -> Period:
    """The period asked for in the query string (see the module docstring)."""
    args = request.args if args is None else args
    today = local_now().date()
    if args.get("from") or args.get("to"):
        first = _day(args["from"], "from") if args.get("from") else None
        last = _day(args["to"], "to") if args.get("to") else today
        if first and first > last:
            raise BadFilter("from must be on or before to.")
        return Period(_utc(first) if first else None, _utc(last + timedelta(days=1)), first, last)
    rng = args.get("range", default)
    if rng not in RANGES:
        rng = default
    if rng == "all":
        return Period(None, None, None, today)
    first = today - timedelta(days={"today": 0, "week": 6, "month": 29}[rng])
    return Period(_utc(first), None, first, today)


def tz_offset() -> str:
    """The campus's UTC offset now, like '+05:30', for CONVERT_TZ in SQL (no time zone tables needed)."""
    minutes = int(local_now().utcoffset().total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    minutes = abs(minutes)
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def local_sql(column: str) -> str:
    """SQL for `column` (naive UTC) in campus time. Use with params (tz_offset(),)."""
    return f"CONVERT_TZ({column}, '+00:00', %s)"


def wants_csv(args=None) -> bool:
    return ((request.args if args is None else args).get("format") or "").lower() == "csv"


def paging(default_limit: int | None = None, args=None) -> tuple[int | None, int]:
    """(limit, offset). limit is None for "everything" (the old behaviour) and for CSV."""
    args = request.args if args is None else args
    if wants_csv(args):
        return CSV_MAX, 0
    try:
        limit = int(args["limit"]) if args.get("limit") else default_limit
        offset = int(args.get("offset") or 0)
    except ValueError:
        raise BadFilter("limit and offset must be whole numbers.")
    if limit is not None:
        limit = max(1, min(limit, MAX_LIMIT))
    return limit, max(0, offset)


def limit_sql(limit: int | None, offset: int) -> tuple[str, tuple]:
    if limit is None:
        return ("", ()) if not offset else (" LIMIT 18446744073709551615 OFFSET %s", (offset,))
    return " LIMIT %s OFFSET %s", (limit, offset)


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    # A cell starting with one of these runs as a formula in Excel; make it plain text.
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def csv_response(rows: list[dict], columns: list[tuple[str, str]], filename: str) -> Response:
    """rows -> a CSV download. columns are (key in each row, header)."""
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow([header for _key, header in columns])
    for row in rows:
        out.writerow([_cell(row.get(key)) for key, _header in columns])
    stamp = local_now().strftime("%Y%m%d-%H%M")
    resp = Response("﻿" + buf.getvalue(), mimetype="text/csv")  # the BOM makes Excel read UTF-8 names
    resp.headers["Content-Disposition"] = f'attachment; filename="j-eats-{filename}-{stamp}.csv"'
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


def list_response(items: list, total: int | None, limit: int | None, offset: int, *,
                  columns: list[tuple[str, str]] | None = None, filename: str = "export", csv_rows=None):
    """A JSON array with paging headers, or the CSV download when ?format=csv."""
    if wants_csv() and columns:
        return csv_response(csv_rows if csv_rows is not None else items, columns, filename)
    resp = jsonify(items)
    if total is not None:
        resp.headers["X-Total-Count"] = str(total)
        if limit is not None and offset + len(items) < total:
            resp.headers["X-Next-Offset"] = str(offset + len(items))
    return resp


def local_text(dt: datetime | None) -> str | None:
    """A naive-UTC database time as campus time text for spreadsheets, like '2026-11-29 16:05'."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(local_now().tzinfo).strftime("%Y-%m-%d %H:%M")
