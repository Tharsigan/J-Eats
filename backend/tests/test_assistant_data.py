"""Joe's live data and housekeeping.

C recommendations, D availability, G payment status, U deletion and
retention, plus the knowledge base checks (files, statuses, search).
"""
from datetime import timedelta

import pytest
from conftest import REPO, answer, ask, call, joe_ready

from assistant import knowledge, recommend, redact


def _user(sql, uid="u_cus"):
    return sql("SELECT * FROM users WHERE id = %s", (uid,))[0]


# ---------------------------------------------------------------- C. recommendations
def test_saved_preference_and_budget_are_hard_filters(app, sql):
    sql("INSERT INTO customer_preferences (user_id, tag_id) VALUES ('u_cus', 'vegetarian')")
    veg = {r["item_id"] for r in sql("SELECT item_id FROM menu_item_tags WHERE tag_id = 'vegetarian'")}
    with app.app_context():
        res = recommend.recommend(_user(sql), budget_max=700)
    assert res["applied"]["savedPreferences"] == ["vegetarian"]
    assert res["items"], res
    for item in res["items"]:
        assert item["id"] in veg and item["price"] <= 700 and "vegetarian" in item["dietTags"]


def test_saved_preference_can_be_turned_off_for_one_question(app, sql):
    sql("INSERT INTO customer_preferences (user_id, tag_id) VALUES ('u_cus', 'vegan')")
    with app.app_context():
        on = recommend.recommend(_user(sql))
        off = recommend.recommend(_user(sql), use_saved_preferences=False)
    assert "savedPreferences" not in off["applied"]
    assert len(off["items"]) >= len(on["items"])


def test_ranking_weights_and_order_are_pinned(app, sql):
    assert recommend.WEIGHTS == {"rating": 1.0, "featured": 0.6, "within_budget": 0.5, "short_wait": 0.8,
                                 "ordered_before": 0.7}
    with app.app_context():
        first = [i["id"] for i in recommend.recommend(_user(sql), limit=8)["items"]]
        again = [i["id"] for i in recommend.recommend(_user(sql), limit=8)["items"]]
    assert first == again and "m_stringhop" not in first and "m_pizza" not in first


def test_relaxation_is_reported_and_never_drops_diet(app, sql):
    with app.app_context():
        res = recommend.recommend(_user(sql), budget_max=360, use_saved_preferences=False)
    assert res["relaxed"] == ["budget"] and [i["id"] for i in res["items"]] == ["m_rolls"]
    with app.app_context():
        res = recommend.recommend(_user(sql), categories=["Pizza"], diet_tags=["vegan"], use_saved_preferences=False)
    assert "category" in res["relaxed"]
    assert all("vegan" in i["dietTags"] for i in res["items"])


def test_spicy_matches_description_only(app, sql):
    with app.app_context():
        res = recommend.recommend(_user(sql), text="something spicy", use_saved_preferences=False)
    assert res["items"]
    for i in res["items"]:
        assert i["matchedOn"] == "description" and "described as spicy" in i["reasons"]


def test_delivery_fee_counts_against_budget(app, sql):
    with app.app_context():
        res = recommend.recommend(_user(sql), budget_max=480, fulfillment="delivery", use_saved_preferences=False)
    # delivery fee 100: only items up to 380 fit
    assert [i["id"] for i in res["items"]] == ["m_rolls"] and res["applied"]["deliveryFeeIncluded"] == 100


def test_ordering_paused_returns_nothing(app, sql):
    sql("UPDATE platform_settings SET ordering_open = FALSE")
    with app.app_context():
        res = recommend.recommend(_user(sql))
    assert res["items"] == [] and res["orderingOpen"] is False


# ---------------------------------------------------------------- D. availability
def test_sold_out_or_closed_items_leave_results_and_old_cards_show_it(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("search_menu", max_price=500),
                       answer("Try {{name:m_rolls}} and {{name:m_choco}}.",
                              refs=[{"kind": "item", "id": "m_rolls"}, {"kind": "item", "id": "m_choco"}]))
    ask(client, customer_headers, conv, "cheap")
    sql("UPDATE menu_items SET stock = 0 WHERE id = 'm_rolls'")
    sql("UPDATE vendors SET open_now = FALSE WHERE id = 'v_fc'")

    fake_gemini.script(call("search_menu", max_price=500), answer("Sorry, nothing right now."))
    ask(client, customer_headers, conv, "cheap again")
    assert {i["id"] for i in fake_gemini.last.tool_results[0][0]["result"]["items"]}.isdisjoint({"m_rolls", "m_choco"})

    msgs = client.get(f"/api/ai/conversations/{conv}", headers=customer_headers).get_json()["messages"]
    cards = {c["id"]: c for c in msgs[1]["cards"]}
    assert cards["m_rolls"]["available"] is False and cards["m_choco"]["available"] is False


def test_card_marks_sold_out_even_if_model_thinks_otherwise(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("get_menu_items", item_ids=["m_stringhop"]),
                       answer("{{name:m_stringhop}} is available now!", refs=[{"kind": "item", "id": "m_stringhop"}]))
    body = ask(client, customer_headers, conv, "hoppers?").get_json()
    assert body["cards"][0]["available"] is False


# ---------------------------------------------------------------- G. payment status
def test_payment_status_for_card_and_wallet_orders(client, customer_headers, fake_gemini):
    order = client.post("/api/orders", json={"lines": [{"itemId": "m_rolls", "quantity": 1}], "fulfillment": "pickup",
                                             "payment": "card", "destination": "", "slot": "12:30", "notes": ""},
                        headers=customer_headers)
    assert order.status_code == 201, order.get_json()
    oid = order.get_json()["orders"][0]["id"]
    conv = joe_ready(client, customer_headers)
    fake_gemini.script([call("get_payment_status", order_id=oid), call("get_payment_status", order_id="JE-1042")],
                       answer("Paid.", refs=[{"kind": "order", "id": oid}]))
    ask(client, customer_headers, conv, "did my payment go through?")
    card, wallet = (r["result"] for r in fake_gemini.last.tool_results[0])
    assert card["method"] == "card" and card["status"] == "paid" and card["total"] == 380
    assert card["card"]["status"] == "paid" and "ref" not in card["card"] and "gatewayId" not in str(card)
    assert wallet == {"orderId": "JE-1042", "method": "wallet", "status": "paid", "total": 850}


# ---------------------------------------------------------------- privacy helpers
@pytest.mark.parametrize("text, removed", [
    ("mail a.b@uni.lk", True), ("+94 77 123 4567", True), ("077-1234567", True), ("200012345678", True),
    ("991234567v", True), ("4111111111111111", True), ("order JE-1045 for Rs. 450", False),
    ("1234567812345678", False),  # fails the Luhn check: not a card number
])
def test_redaction(text, removed):
    out, changed = redact.redact_text(text)
    assert changed is removed and (("[removed]" in out) is removed)


# ---------------------------------------------------------------- U. deletion and retention
def test_delete_one_and_all_conversations(client, customer_headers, fake_gemini, sql):
    a = joe_ready(client, customer_headers)
    fake_gemini.script(answer("Hi"))
    mid = ask(client, customer_headers, a, "hello").get_json()["messageId"]
    client.post(f"/api/ai/messages/{mid}/feedback", json={"rating": "up"}, headers=customer_headers)
    b = joe_ready(client, customer_headers)
    c = joe_ready(client, customer_headers)
    assert len(client.get("/api/ai/conversations", headers=customer_headers).get_json()) == 3

    assert client.delete(f"/api/ai/conversations/{a}", headers=customer_headers).get_json() == {"ok": True}
    assert sql("SELECT COUNT(*) AS n FROM ai_messages")[0]["n"] == 0
    assert sql("SELECT COUNT(*) AS n FROM ai_feedback")[0]["n"] == 0
    assert sql("SELECT COUNT(*) AS n FROM ai_requests")[0]["n"] == 1  # counts only, no text
    assert client.get(f"/api/ai/conversations/{a}", headers=customer_headers).status_code == 404

    res = client.delete("/api/ai/conversations", headers=customer_headers).get_json()
    assert res == {"ok": True, "deleted": 2}
    assert {b, c}.isdisjoint({r["id"] for r in sql("SELECT id FROM ai_conversations")})


def test_retention_cleanup_in_background_pass(app, client, customer_headers, fake_gemini, sql):
    import background
    from common import utcnow

    old = joe_ready(client, customer_headers)
    fresh = joe_ready(client, customer_headers)
    fake_gemini.script(answer("Hi"))
    ask(client, customer_headers, old, "hello")
    sql("UPDATE ai_conversations SET last_message_at = %s WHERE id = %s", (utcnow() - timedelta(days=31), old))
    sql("UPDATE ai_requests SET created_at = %s", (utcnow() - timedelta(days=91),))
    with app.app_context():
        out = background.run_once()
    assert out["assistant"] == ["conversations:1", "requests:1"]
    assert [r["id"] for r in sql("SELECT id FROM ai_conversations")] == [fresh]
    assert sql("SELECT COUNT(*) AS n FROM ai_messages")[0]["n"] == 0
    with app.app_context():
        assert background.run_once()["assistant"] == []  # safe to repeat


def test_cleanup_skips_while_another_process_holds_the_lock(app, sql):
    import background
    import pymysql
    from conftest import SERVER, TEST_DB

    other = pymysql.connect(**SERVER, database=TEST_DB)
    try:
        with other.cursor() as cur:
            cur.execute("SELECT GET_LOCK(%s, 0)", (background.LOCK_NAME,))
        with app.app_context():
            assert background.run_once() == {"skipped": True}
    finally:
        other.close()


# ---------------------------------------------------------------- knowledge base
def test_knowledge_source_files_exist():
    missing = []
    for path in sorted(knowledge.FOLDER.glob("*.md")):
        doc, sections = knowledge.parse_file(path)
        assert sections, path.name
        for src in doc.source_files:
            if not (REPO / src).exists():
                missing.append(f"{path.name}: {src}")
    assert not missing, missing


def test_knowledge_statuses_match_order_flow():
    import order_flow

    doc, _ = knowledge.parse_file(knowledge.FOLDER / "06-order-tracking.md")
    assert set(doc.statuses) == set(order_flow.STATUSES)


def test_knowledge_search_by_role():
    idx = knowledge.index()
    assert idx.search("how do I become a rider", "customer")[0]["id"].startswith("riders#")
    assert idx.search("refund when cancelled", "customer")[0]["id"].startswith("refunds#")
    assert idx.search("zzzz qqqq", "customer") == []
    for hit in idx.search("payout earnings", "customer"):
        assert "customer" in idx_roles(idx, hit["id"])


def idx_roles(idx, chunk_id):
    return next(c.doc.roles for c in idx.chunks if c.id == chunk_id)
