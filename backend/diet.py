"""Dietary labels on menu items and the labels customers ask for (roadmap Phase 4).

A label on an item (menu_item_tags) means the item MEETS it: "vegetarian",
"nut_free" ... A customer's preferences (customer_preferences) are labels they
need, so an item clashes with a preference it does not carry.

Every function takes `q`, a query function (db.query or tx.query), so it works
inside and outside a transaction.
"""


def all_tags(q) -> list[dict]:
    return [
        {"id": t["id"], "label": t["label"], "description": t["description"] or ""}
        for t in q("SELECT * FROM dietary_tags ORDER BY sort_order, id")
    ]


def attach(q, rows: list[dict]) -> list[dict]:
    """Set row["diet_tags"] (a sorted list of tag ids) on menu_items rows. Returns rows."""
    if not rows:
        return rows
    ids = [r["id"] for r in rows]
    marks = ", ".join(["%s"] * len(ids))
    found: dict[str, list[str]] = {i: [] for i in ids}
    for t in q(
        f"""SELECT it.item_id, it.tag_id FROM menu_item_tags it JOIN dietary_tags d ON d.id = it.tag_id
            WHERE it.item_id IN ({marks}) ORDER BY d.sort_order, d.id""",
        tuple(ids),
    ):
        found[t["item_id"]].append(t["tag_id"])
    for r in rows:
        r["diet_tags"] = found[r["id"]]
    return rows


def clean(q, raw) -> list[str]:
    """Validate a list of tag ids from a request. Raises ValueError with a message."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [p for p in raw.split(",")]
    if not isinstance(raw, list):
        raise ValueError("Dietary labels must be a list.")
    wanted = []
    for t in raw:
        t = str(t or "").strip().lower().replace("-", "_").replace(" ", "_")
        if t and t not in wanted:
            wanted.append(t)
    if len(wanted) > 20:
        raise ValueError("Choose up to 20 dietary labels.")
    known = {t["id"] for t in q("SELECT id FROM dietary_tags")}
    unknown = [t for t in wanted if t not in known]
    if unknown:
        raise ValueError(f"Unknown dietary label: {', '.join(unknown)}.")
    return wanted


def preferences(q, user_id: str) -> list[str]:
    return [
        r["tag_id"]
        for r in q(
            """SELECT p.tag_id FROM customer_preferences p JOIN dietary_tags d ON d.id = p.tag_id
               WHERE p.user_id = %s ORDER BY d.sort_order, d.id""",
            (user_id,),
        )
    ]


def set_item_tags(tx, item_id: str, tags: list[str]) -> None:
    tx.execute("DELETE FROM menu_item_tags WHERE item_id = %s", (item_id,))
    if tags:
        tx.executemany("INSERT INTO menu_item_tags (item_id, tag_id) VALUES (%s, %s)", [(item_id, t) for t in tags])


def clashes(q, user_id: str, item_rows: list[dict]) -> list[dict]:
    """Items that miss one of the customer's preferences: [{itemId, name, missing: [labels]}]."""
    prefs = preferences(q, user_id)
    if not prefs or not item_rows:
        return []
    labels = {t["id"]: t["label"] for t in all_tags(q)}
    rows = [dict(r) for r in item_rows]
    attach(q, rows)
    out = []
    for r in rows:
        missing = [labels[p] for p in prefs if p not in r["diet_tags"]]
        if missing:
            out.append({"itemId": r["id"], "name": r["name"], "missing": missing})
    return out
