"""Campus map locations (cafeterias and pickup points).

GET /api/locations              -> every active location, in map order
GET /api/locations?kind=pickup  -> only pickup points (or kind=cafeteria)

Each item has the frontend `MapPoint` shape {id, name, kind, x, y} plus
vendorId (cafeteria pins), aliases (words used to match a typed place name),
showOnMap and matchPriority. x / y are positions on the schematic campus map
(0-100), not GPS. Rows live in `campus_locations` (migration 003).
"""
import pymysql
from flask import Blueprint, jsonify, request

from common import error
from db import query

bp = Blueprint("locations", __name__)

KINDS = {"cafeteria", "pickup"}
NO_TABLE = 1146  # MariaDB: table doesn't exist


def _coord(value) -> float:
    f = float(value)
    return int(f) if f.is_integer() else round(f, 2)


def location_json(row: dict) -> dict:
    data = {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "x": _coord(row["x"]),
        "y": _coord(row["y"]),
        "aliases": [a.strip() for a in (row["aliases"] or "").split(",") if a.strip()],
        "showOnMap": bool(row["show_on_map"]),
        "matchPriority": row["match_priority"],
    }
    if row["vendor_id"]:
        data["vendorId"] = row["vendor_id"]
    return data


@bp.get("/locations")
def list_locations():
    kind = (request.args.get("kind") or "").strip().lower()
    if kind and kind not in KINDS:
        return error(400, "kind must be 'cafeteria' or 'pickup'.")
    sql = (
        "SELECT id, name, kind, x, y, vendor_id, aliases, show_on_map, match_priority "
        "FROM campus_locations WHERE active = TRUE"
    )
    params: tuple = ()
    if kind:
        sql += " AND kind = %s"
        params = (kind,)
    sql += " ORDER BY sort_order, name"
    try:
        rows = query(sql, params)
    except pymysql.err.ProgrammingError as exc:
        if exc.args and exc.args[0] == NO_TABLE:
            return error(503, "Campus locations are not set up yet. Run `python migrate.py` in backend/.")
        raise
    return jsonify([location_json(r) for r in rows])
