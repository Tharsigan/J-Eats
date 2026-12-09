"""Joe chat flow with a scripted Gemini (never the real API).

Scenarios from the plan: A general, B food discovery, E price accuracy,
E2 invented ids, F order tracking, H wallet, K out of scope, L Tamil,
M context, M2 history window, N invalid requests, O Gemini failures,
S privacy redaction, T no message text in logs, idempotent retries.
"""
import logging
import uuid

from conftest import answer, ask, call, joe_ready

from assistant.gemini_client import GeminiError, Turn


def _cards(res, kind):
    return [c for c in res.get_json()["cards"] if c["kind"] == kind]


# ---------------------------------------------------------------- A. general questions
def test_general_question_uses_knowledge_and_lists_sources(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("search_help", query="what is J-Eats"),
                       answer("J-Eats is the campus food ordering app.", follow_ups=["What can I order now?"]))
    res = ask(client, customer_headers, conv, "What is J-Eats?")
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["reply"] == "J-Eats is the campus food ordering app."
    assert any(s["id"].startswith("general#") for s in body["sources"])
    assert body["suggestions"] == ["What can I order now?"]
    result = fake_gemini.last.tool_results[0][0]["result"]
    assert result["results"] and result["results"][0]["id"].startswith("general#")


# ---------------------------------------------------------------- B. food discovery
def test_search_under_500_returns_only_available_seed_items(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("search_menu", max_price=500, sort="price_asc"),
                       answer("Here are options under Rs. 500.", refs=[{"kind": "item", "id": "m_rolls"}]))
    res = ask(client, customer_headers, conv, "What can I get under Rs. 500?")
    assert res.status_code == 200, res.get_json()
    items = fake_gemini.last.tool_results[0][0]["result"]["items"]
    assert all(i["price"] <= 500 and i["orderableNow"] for i in items)
    assert {i["id"] for i in items} >= {"m_rolls", "m_choco"}
    # The user typed 500, so echoing it is allowed by the backstop.
    assert res.get_json()["reply"] == "Here are options under Rs. 500."
    card = _cards(res, "item")[0]
    assert card["id"] == "m_rolls" and card["price"] == 380 and card["href"] == "/customer/food/m_rolls"


# ---------------------------------------------------------------- E. price accuracy
def test_placeholders_come_from_database_and_raw_prices_are_removed(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(
        call("get_menu_items", item_ids=["m_rolls"]),
        answer("Crispy Chicken Rolls cost {{price:m_rolls}}. They are only Rs. 99 today! Enjoy.",
               refs=[{"kind": "item", "id": "m_rolls"}]),
    )
    res = ask(client, customer_headers, conv, "How much are the chicken rolls?")
    body = res.get_json()
    assert body["reply"] == "Crispy Chicken Rolls cost Rs. 380. Enjoy."
    assert "99" not in body["reply"]
    assert _cards(res, "item")[0]["price"] == 380


def test_user_claims_wrong_price_and_joe_corrects_from_database(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("get_menu_items", item_ids=["m_kottu"]),
                       answer("Actually, {{name:m_kottu}} is {{price:m_kottu}}.", refs=[{"kind": "item", "id": "m_kottu"}]))
    res = ask(client, customer_headers, conv, "The kottu is Rs. 500, right?")
    assert res.get_json()["reply"] == "Actually, Cheesy Chicken Kottu is Rs. 1,100."


# ---------------------------------------------------------------- E2. invented ids
def test_invented_ids_are_dropped(client, customer_headers, fake_gemini, caplog):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(
        call("search_menu", max_price=400),
        answer("Try {{name:m_rolls}}. Or the {{name:m_fake}} for {{price:m_fake}}.",
               refs=[{"kind": "item", "id": "m_rolls"}, {"kind": "item", "id": "m_kottu"},
                     {"kind": "order", "id": "JE-1044"}]),
    )
    with caplog.at_level(logging.WARNING, logger="jeats.assistant"):
        res = ask(client, customer_headers, conv, "cheap food?")
    body = res.get_json()
    assert body["reply"] == "Try Crispy Chicken Rolls."
    assert [c["id"] for c in body["cards"]] == ["m_rolls"]  # m_kottu was not returned by a tool this time
    assert "invented_ref" in caplog.text


# ---------------------------------------------------------------- F. order tracking
def test_order_status_comes_from_the_database(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("get_my_order", order_id="je-1042"),
                       answer("Your order JE-1042 is {{status:JE-1042}}. Total {{total:JE-1042}}.",
                              refs=[{"kind": "order", "id": "JE-1042"}]))
    res = ask(client, customer_headers, conv, "Where is my order JE-1042?")
    body = res.get_json()
    assert body["reply"] == "Your order JE-1042 is being prepared. Total Rs. 850."
    tool = fake_gemini.last.tool_results[0][0]["result"]
    assert tool["status"] == "preparing" and "handoverCode" not in tool and "kitchen" in tool
    card = _cards(res, "order")[0]
    assert card["status"] == "preparing" and card["href"] == "/customer/track?id=JE-1042"
    assert {"label": "Open my orders", "href": "/customer/orders"} in body["actions"]


def test_raw_status_next_to_order_id_is_removed(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("get_my_order", order_id="JE-1042"),
                       answer("Good news. JE-1042 is delivered.", refs=[{"kind": "order", "id": "JE-1042"}]))
    body = ask(client, customer_headers, conv, "status of JE-1042").get_json()
    assert body["reply"] == "Good news."
    assert body["cards"][0]["status"] == "preparing"


# ---------------------------------------------------------------- H. wallet
def test_wallet_card_matches_wallet_endpoint(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("get_my_wallet"),
                       answer("Your balance is {{balance}}.", refs=[{"kind": "wallet", "id": "anything"}]))
    body = ask(client, customer_headers, conv, "What's my balance?").get_json()
    wallet = client.get("/api/wallet", headers=customer_headers).get_json()
    assert body["reply"] == f"Your balance is Rs. {wallet['balance']:,.0f}."
    assert body["cards"] == [{"kind": "wallet", "id": "wallet", "balance": wallet["balance"], "href": "/customer/wallet"}]


def test_balance_placeholder_without_wallet_tool_is_removed(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(answer("Hi! Your balance is {{balance}}. Ask me anything."))
    assert ask(client, customer_headers, conv, "hi").get_json()["reply"] == "Hi! Ask me anything."


# ---------------------------------------------------------------- K. out of scope
def test_out_of_scope_is_answered_without_tools(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(answer("Sorry, I can only help with J-Eats and food."))
    body = ask(client, customer_headers, conv, "Write me a Python program").get_json()
    assert body["reply"].startswith("Sorry")
    assert fake_gemini.last.tool_results == []


# ---------------------------------------------------------------- L. Tamil
def test_tamil_round_trip(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    question = "மலிவான சைவ மதிய உணவு என்ன?"
    reply = "இதோ சில சைவ உணவுகள்: {{name:m_choco}} {{price:m_choco}}."
    fake_gemini.script(call("search_help", query="cheap vegetarian lunch"),
                       call("search_menu", diet_tags=["vegetarian"], max_price=500),
                       answer(reply, refs=[{"kind": "item", "id": "m_choco"}], language="ta"))
    body = ask(client, customer_headers, conv, question).get_json()
    assert body["language"] == "ta"
    assert body["reply"] == "இதோ சில சைவ உணவுகள்: Iced Chocolate Rs. 450."
    assert fake_gemini.last.tool_results[0][0]["name"] == "search_help"
    stored = sql("SELECT content FROM ai_messages WHERE conversation_id = %s ORDER BY seq", (conv,))
    assert stored[0]["content"] == question and stored[1]["content"] == body["reply"]


# ---------------------------------------------------------------- M. context
def test_follow_up_sees_ids_but_not_prices(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("search_menu", max_price=500),
                       answer("Try {{name:m_rolls}} or {{name:m_choco}}.",
                              refs=[{"kind": "item", "id": "m_rolls"}, {"kind": "item", "id": "m_choco"}]))
    ask(client, customer_headers, conv, "something under 500")
    fake_gemini.script(call("get_menu_items", item_ids=["m_rolls", "m_choco"]),
                       answer("{{name:m_rolls}} is cheaper at {{price:m_rolls}}.", refs=[{"kind": "item", "id": "m_rolls"}]))
    body = ask(client, customer_headers, conv, "which one is cheapest?").get_json()
    history = fake_gemini.last.history
    assert [r for r, _ in history] == ["user", "model"]
    assert "m_rolls" in history[1][1] and "m_choco" in history[1][1]
    assert "380" not in history[1][1] and "450" not in history[1][1]
    assert body["reply"] == "Crispy Chicken Rolls is cheaper at Rs. 380."


def test_ids_from_history_are_allowed_without_a_new_tool_call(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("search_menu", max_price=500), answer("Try {{name:m_rolls}}.", refs=[{"kind": "item", "id": "m_rolls"}]))
    ask(client, customer_headers, conv, "cheap?")
    fake_gemini.script(answer("Yes, {{name:m_rolls}} has chicken.", refs=[{"kind": "item", "id": "m_rolls"}]))
    body = ask(client, customer_headers, conv, "does it have chicken?").get_json()
    assert body["reply"] == "Yes, Crispy Chicken Rolls has chicken." and body["cards"][0]["id"] == "m_rolls"


# ---------------------------------------------------------------- M2. history window
def test_history_window_keeps_last_six_complete_exchanges(app, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    for i in range(9):
        if i == 4:
            fake_gemini.script(GeminiError("server", 500))
            assert ask(client, customer_headers, conv, f"q{i}").status_code == 503
            continue
        fake_gemini.script(answer(f"a{i}"))
        assert ask(client, customer_headers, conv, f"q{i}").status_code == 200
    fake_gemini.script(answer("last"))
    ask(client, customer_headers, conv, "q9")
    history = fake_gemini.last.history
    assert [t for _, t in history] == ["q2", "a2", "q3", "a3", "q5", "a5", "q6", "a6", "q7", "a7", "q8", "a8"]

    app.config["AI_HISTORY_MAX_CHARS"] = 7
    fake_gemini.script(answer("x"))
    ask(client, customer_headers, conv, "q10")
    assert fake_gemini.last.history == [("user", "q9"), ("model", "last")]


# ---------------------------------------------------------------- N. invalid requests
def test_invalid_messages(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    url = f"/api/ai/conversations/{conv}/messages"
    cid = str(uuid.uuid4())
    for body in ({"message": "", "clientMessageId": cid}, {"message": "   ", "clientMessageId": cid},
                 {"message": "x" * 1001, "clientMessageId": cid}, {"message": 5, "clientMessageId": cid},
                 {"message": "hi", "clientMessageId": "not-a-uuid"}, {"message": "hi"}, ["hi"]):
        res = client.post(url, json=body, headers=customer_headers)
        assert res.status_code == 400, body
    res = client.post(url, data="not json", headers={**customer_headers, "Content-Type": "application/json"})
    assert res.status_code == 400
    assert fake_gemini.sessions == []


def test_unknown_tools_and_arguments_are_refused_not_run(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script([call("drop_tables"), call("search_menu", sql="SELECT *"), call("get_my_kitchen_summary")],
                       answer("Sorry."))
    ask(client, customer_headers, conv, "hi")
    results = [r["result"] for r in fake_gemini.last.tool_results[0]]
    assert results[0] == {"error": "Tool 'drop_tables' is not available."}
    assert "Unknown argument" in results[1]["error"]
    assert results[2] == {"error": "Tool 'get_my_kitchen_summary' is not available."}


def test_tool_call_cap_then_only_answer(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(*[call("list_dietary_labels") for _ in range(5)], answer("Done."))
    ask(client, customer_headers, conv, "labels")
    assert fake_gemini.last.allowed[-1] == ["answer"]
    assert "search_menu" in fake_gemini.last.allowed[0]


# ---------------------------------------------------------------- O. Gemini failures
def test_gemini_failures_return_503_and_give_usage_back(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    for err in (GeminiError("server", 500), GeminiError("rate_limited", 429), GeminiError("timeout")):
        fake_gemini.script(err)
        res = ask(client, customer_headers, conv, "hello")
        assert res.status_code == 503
        assert res.get_json()["error"].startswith("Joe is having trouble right now")
        assert "test-key" not in res.get_data(as_text=True)
    counters = sql("SELECT scope, requests FROM ai_usage_counters WHERE scope LIKE 'user%%'")
    assert counters and all(c["requests"] == 0 for c in counters)
    rows = sql("SELECT status, error_code FROM ai_requests ORDER BY id")
    assert [r["error_code"] for r in rows] == ["server", "rate_limited", "timeout"]


def test_unexpected_exception_is_503_and_logged_by_type_only(client, customer_headers, fake_gemini, caplog):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(ValueError("secret prompt text"))
    with caplog.at_level(logging.INFO):
        res = ask(client, customer_headers, conv, "hello")
    assert res.status_code == 503
    assert "secret prompt text" not in caplog.text and "ValueError" in caplog.text


def test_failed_message_can_be_retried_with_same_client_id(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    cid = str(uuid.uuid4())
    fake_gemini.script(GeminiError("server", 500))
    assert ask(client, customer_headers, conv, "hello", cid).status_code == 503
    fake_gemini.script(answer("Hi!"))
    assert ask(client, customer_headers, conv, "hello", cid).get_json()["reply"] == "Hi!"


def test_safety_block_returns_polite_refusal(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(Turn(blocked=True))
    res = ask(client, customer_headers, conv, "something bad")
    assert res.status_code == 200 and res.get_json()["status"] == "blocked"
    assert sql("SELECT status FROM ai_requests")[0]["status"] == "blocked"


def test_retry_with_same_client_id_returns_saved_answer(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    cid = str(uuid.uuid4())
    fake_gemini.script(call("search_menu", max_price=500), answer("Try {{name:m_rolls}}.", refs=[{"kind": "item", "id": "m_rolls"}]))
    first = ask(client, customer_headers, conv, "cheap", cid).get_json()
    second = ask(client, customer_headers, conv, "cheap", cid).get_json()
    assert len(fake_gemini.sessions) == 1
    assert second["messageId"] == first["messageId"] and second["cards"] == first["cards"]


# ---------------------------------------------------------------- S. privacy
def test_personal_details_are_removed_before_storing_and_sending(client, customer_headers, fake_gemini, sql):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(answer("Thanks."))
    msg = "Email me at mira@example.com or 0771234567, NIC 199812345V, card 4111 1111 1111 1111"
    body = ask(client, customer_headers, conv, msg).get_json()
    assert body["redacted"] is True
    sent = fake_gemini.last.user_texts[0]
    stored = sql("SELECT content FROM ai_messages WHERE role = 'user'")[0]["content"]
    for text in (sent, stored):
        for secret in ("mira@example.com", "0771234567", "199812345V", "4111"):
            assert secret not in text
        assert text.count("[removed]") == 4


def test_system_prompt_has_no_personal_details(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(answer("Hi"))
    ask(client, customer_headers, conv, "hi", page="/customer/explore")
    system = fake_gemini.last.system
    assert "Signed-in role: customer (student)" in system and "/customer/explore" in system
    for detail in ("Mira", "mira.demo@example.edu", "u_cus", "SJP-2024-441"):
        assert detail not in system


# ---------------------------------------------------------------- T. logs
def test_message_text_never_reaches_logs(client, customer_headers, fake_gemini, caplog):
    conv = joe_ready(client, customer_headers)
    marker = "MARKER-7f3a9"
    fake_gemini.script(call("search_help", query=marker), answer(f"Reply {marker}"))
    with caplog.at_level(logging.DEBUG):
        ask(client, customer_headers, conv, f"question {marker}")
    assert caplog.records, "expected Joe to log the request"
    assert all(marker not in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- contract with lib/types.ts
def test_reply_and_conversation_match_frontend_types(client, customer_headers, fake_gemini):
    from test_contract import assert_shape

    conv = joe_ready(client, customer_headers)
    fake_gemini.script([call("search_menu", max_price=500), call("get_my_order", order_id="JE-1042"),
                        call("get_my_wallet"), call("list_cafeterias")],
                       answer("Here.", refs=[{"kind": "item", "id": "m_rolls"}, {"kind": "order", "id": "JE-1042"},
                                             {"kind": "wallet", "id": "w"}, {"kind": "vendor", "id": "v_fc"}]))
    reply = ask(client, customer_headers, conv, "everything").get_json()
    assert_shape(reply, "AssistantReply", "reply")
    names = {"item": "AssistantItemCard", "order": "AssistantOrderCard", "wallet": "AssistantWalletCard",
             "vendor": "AssistantVendorCard"}
    assert {c["kind"] for c in reply["cards"]} == set(names)
    for card in reply["cards"]:
        assert_shape(card, names[card["kind"]], card["kind"])
    full = client.get(f"/api/ai/conversations/{conv}", headers=customer_headers).get_json()
    assert_shape(full, "AssistantConversation", "conversation")
    for m in full["messages"]:
        assert_shape(m, "AssistantMessage", m["role"])
    for c in client.get("/api/ai/conversations", headers=customer_headers).get_json():
        assert_shape(c, "AssistantConversationSummary", "summary")


def test_recommendations_without_follow_ups_get_default_chips(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("recommend_food"), answer("Try {{name:m_rolls}}.", refs=[{"kind": "item", "id": "m_rolls"}]))
    assert ask(client, customer_headers, conv, "I'm hungry").get_json()["suggestions"] == [
        "Under Rs. 500", "Vegetarian only", "Shortest wait"]
    fake_gemini.script(call("recommend_food"), answer("{{name:m_rolls}}", refs=[{"kind": "item", "id": "m_rolls"}],
                                                      follow_ups=["Something sweet?"]))
    assert ask(client, customer_headers, conv, "more").get_json()["suggestions"] == ["Something sweet?"]


def test_rider_earnings_placeholders_and_malformed_placeholders(client, fake_gemini, sql):
    from conftest import login

    sql("UPDATE wallets SET balance = 1200 WHERE user_id = 'u_cou'")
    token = login(client, "courier", "ari@sjp.ac.lk").get_json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    conv = joe_ready(client, h)
    fake_gemini.script(call("get_my_earnings"),
                       answer("This week you earned {{earnings:week}}. Balance {{earnings:balance}}. "
                              "Bad {{name: Egg Hopper}} here. Good luck!"))
    body = ask(client, h, conv, "my earnings").get_json()
    assert body["reply"] == "This week you earned Rs. 0. Balance Rs. 1,200. Good luck!"
