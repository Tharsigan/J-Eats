"""Phase 3: Explore Foods ads (admin approval) and cafeteria featured foods (routes/promotions.py)."""
import io
import struct
import threading
import zlib
from datetime import datetime, timedelta, timezone

import pytest

from conftest import login


def headers(client, role, ident, **extra):
    res = login(client, role, ident, **extra)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture()
def caf(client):
    return headers(client, "cafeteria", "canteen@sjp.ac.lk")  # Central Canteen (v_cc)


@pytest.fixture()
def caf2(client):
    return headers(client, "cafeteria", "cafe@sjp.ac.lk")  # Faculty Café (v_fc)


def png(w, h):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\x80\x40\x20" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def at(hours):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def ask(client, h, *, hours=30, image=None, name="ad.png", title="Kottu Friday", desc="Half-price cheesy kottu all evening."):
    data = {"title": title, "description": desc, "startAt": at(hours)}
    if image is not False:
        data["image"] = (io.BytesIO(image if image is not None else png(1200, 675)), name)
    return client.post("/api/cafeteria/ads", data=data, headers=h, content_type="multipart/form-data")


def live(client):
    return client.get("/api/ads/live").get_json()["ads"]


# ------------------------------------------------------------------ System A: Explore ads
def test_ad_must_be_asked_24_hours_ahead(client, caf):
    res = ask(client, caf, hours=23)
    assert res.status_code == 400 and res.get_json()["field"] == "startAt"
    assert ask(client, caf, hours=25).status_code == 201


def test_one_request_per_cafeteria_per_day(client, caf, caf2, sql):
    assert ask(client, caf).status_code == 201
    res = ask(client, caf, hours=50)
    assert res.status_code == 409 and "today" in res.get_json()["error"]
    # Withdrawing doesn't free the day (no request spamming); another cafeteria is unaffected.
    aid = sql("SELECT id FROM explore_ads WHERE vendor_id='v_cc'")[0]["id"]
    assert client.post(f"/api/cafeteria/ads/{aid}/withdraw", headers=caf).status_code == 200
    assert ask(client, caf, hours=50).status_code == 409
    assert ask(client, caf2).status_code == 201
    rules = client.get("/api/cafeteria/ads", headers=caf).get_json()["rules"]
    assert rules["canSubmitToday"] is False and rules["leadHours"] == 24


def test_two_requests_at_once_only_one_is_kept(app, caf, sql):
    codes = []

    def send():
        codes.append(ask(app.test_client(), caf).status_code)

    threads = [threading.Thread(target=send) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201, 409]
    assert sql("SELECT COUNT(*) n FROM explore_ads")[0]["n"] == 1


def test_image_rules(client, caf):
    for img, name, why in ((png(800, 800), "ad.png", "16:9"), (png(320, 180), "ad.png", "too small"),
                           (b"%PDF-1.4 nope", "ad.pdf", "JPG"), (png(1200, 675), "ad.jpg", "JPG")):
        res = ask(client, caf, image=img, name=name)
        assert res.status_code == 400 and res.get_json()["field"] == "image", (name, res.get_json())
        assert why in res.get_json()["error"]
    assert ask(client, caf, image=False).status_code == 400
    big = png(1200, 675) + b"\x00" * (5 * 1024 * 1024)
    res = ask(client, caf, image=big)
    assert res.status_code in (400, 413)
    assert ask(client, caf).status_code == 201


def test_pending_and_rejected_never_show_and_only_admins_review(client, caf, admin_headers, customer_headers, sql):
    aid = ask(client, caf, hours=25).get_json()["id"]
    sql("UPDATE explore_ads SET requested_start = UTC_TIMESTAMP() - INTERVAL 1 MINUTE WHERE id=%s", (aid,))
    assert live(client) == []
    for h in (caf, customer_headers):
        assert client.post(f"/api/admin/ads/{aid}/approve", json={}, headers=h).status_code == 403
    # Private image until approved: the cafeteria and admins only.
    assert client.get(f"/api/media/ads/{aid}").status_code == 404
    assert client.get(f"/api/media/ads/{aid}", headers=caf).status_code == 200
    assert client.get(f"/api/media/ads/{aid}", headers=admin_headers).status_code == 200
    res = client.post(f"/api/admin/ads/{aid}/reject", json={"reason": ""}, headers=admin_headers)
    assert res.status_code == 400
    res = client.post(f"/api/admin/ads/{aid}/reject", json={"reason": "Photo is blurry"}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "rejected"
    assert live(client) == []
    assert client.post(f"/api/admin/ads/{aid}/approve", json={}, headers=admin_headers).status_code == 409
    mine = client.get("/api/cafeteria/ads", headers=caf).get_json()["ads"][0]
    assert mine["rejectReason"] == "Photo is blurry"
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title='Explore ad not approved'")[0]["n"] >= 1


def test_approved_ad_shows_for_24_hours_then_expires(client, caf, admin_headers):
    aid = ask(client, caf, hours=30).get_json()["id"]
    start = at(0.01)  # the admin starts it now-ish
    res = client.post(f"/api/admin/ads/{aid}/approve", json={"startAt": start}, headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    ad = res.get_json()
    assert ad["status"] == "approved"
    s, e = (datetime.fromisoformat(ad[k].replace("Z", "+00:00")) for k in ("approvedStart", "approvedEnd"))
    assert e - s == timedelta(hours=24)


def test_live_window(client, caf, admin_headers, sql):
    aid = ask(client, caf, hours=30).get_json()["id"]
    assert client.post(f"/api/admin/ads/{aid}/approve", json={}, headers=admin_headers).status_code == 200
    assert live(client) == []  # scheduled for later: not yet
    body = client.get("/api/ads/live").get_json()
    assert body["nextChangeAt"]  # screens know when to look again
    sql("""UPDATE explore_ads SET approved_start = UTC_TIMESTAMP() - INTERVAL 1 HOUR,
                                  approved_end = UTC_TIMESTAMP() + INTERVAL 23 HOUR WHERE id=%s""", (aid,))
    [ad] = live(client)
    assert ad["id"] == aid and ad["vendorName"] == "Central Canteen" and "status" not in ad
    assert client.get(f"/api/media/ads/{aid}").status_code == 200
    sql("""UPDATE explore_ads SET approved_start = UTC_TIMESTAMP() - INTERVAL 25 HOUR,
                                  approved_end = UTC_TIMESTAMP() - INTERVAL 1 HOUR WHERE id=%s""", (aid,))
    assert live(client) == []
    assert client.get("/api/cafeteria/ads", headers=caf).get_json()["ads"][0]["displayStatus"] == "expired"


def test_no_overlapping_approved_ads_for_one_cafeteria(client, caf, admin_headers, sql):
    first = ask(client, caf, hours=30).get_json()["id"]
    sql("UPDATE explore_ads SET request_day = request_day - INTERVAL 1 DAY WHERE id=%s", (first,))
    second = ask(client, caf, hours=40).get_json()["id"]
    assert client.post(f"/api/admin/ads/{first}/approve", json={}, headers=admin_headers).status_code == 200
    res = client.post(f"/api/admin/ads/{second}/approve", json={}, headers=admin_headers)
    assert res.status_code == 409 and res.get_json()["field"] == "startAt"
    res = client.post(f"/api/admin/ads/{second}/approve", json={"startAt": at(60)}, headers=admin_headers)
    assert res.status_code == 200


def test_cafeteria_sees_only_its_own_requests(client, caf, caf2):
    aid = ask(client, caf).get_json()["id"]
    assert client.get("/api/cafeteria/ads", headers=caf2).get_json()["ads"] == []
    assert client.post(f"/api/cafeteria/ads/{aid}/withdraw", headers=caf2).status_code == 404
    assert client.get(f"/api/media/ads/{aid}", headers=caf2).status_code == 404


# ------------------------------------------------------------------ System B: featured foods
def test_feature_up_to_three_own_available_foods_without_approval(client, caf, sql):
    sql("""INSERT INTO menu_items (id, vendor_id, name, slug, category, price, stock, available)
           VALUES ('m_extra1', 'v_cc', 'Extra One', 'extra-one', 'Snacks', 200, 10, TRUE),
                  ('m_extra2', 'v_cc', 'Extra Two', 'extra-two', 'Snacks', 250, 10, TRUE)""")
    res = client.put("/api/cafeteria/featured", json={"itemIds": ["m_kottu", "m_rice_curry", "m_extra1"]}, headers=caf)
    assert res.status_code == 200, res.get_json()
    assert [i["itemId"] for i in res.get_json()["items"]] == ["m_kottu", "m_rice_curry", "m_extra1"]
    assert [i["itemId"] for i in client.get("/api/vendors/v_cc/featured").get_json()] == ["m_kottu", "m_rice_curry", "m_extra1"]
    # No admin step: it shows at once, and no approval notification is sent.
    assert sql("SELECT COUNT(*) n FROM notifications WHERE title LIKE '%%featured%%'")[0]["n"] == 0
    res = client.put("/api/cafeteria/featured", json={"itemIds": ["m_kottu", "m_rice_curry", "m_extra1", "m_extra2"]}, headers=caf)
    assert res.status_code == 400
    assert client.put("/api/cafeteria/featured", json={"itemIds": ["m_kottu", "m_kottu"]}, headers=caf).status_code == 400
    # Another cafeteria's food can't be featured.
    assert client.put("/api/cafeteria/featured", json={"itemIds": ["m_burger"]}, headers=caf).status_code == 404
    # Change and remove.
    res = client.put("/api/cafeteria/featured", json={"itemIds": ["m_extra2"]}, headers=caf)
    assert [i["itemId"] for i in res.get_json()["items"]] == ["m_extra2"]
    assert client.put("/api/cafeteria/featured", json={"itemIds": []}, headers=caf).get_json()["items"] == []


def test_unavailable_featured_food_is_hidden_and_comes_back(client, caf, sql):
    client.put("/api/cafeteria/featured", json={"itemIds": ["m_kottu", "m_rice_curry"]}, headers=caf)
    sql("UPDATE menu_items SET stock = 0 WHERE id = 'm_kottu'")
    assert [i["itemId"] for i in client.get("/api/vendors/v_cc/featured").get_json()] == ["m_rice_curry"]
    mine = {i["itemId"]: i for i in client.get("/api/cafeteria/featured", headers=caf).get_json()["items"]}
    assert mine["m_kottu"]["visible"] is False and mine["m_kottu"]["hiddenReason"] == "sold_out"
    sql("UPDATE menu_items SET available = FALSE WHERE id = 'm_rice_curry'")
    assert client.get("/api/vendors/v_cc/featured").get_json() == []
    # Sold-out food can't be newly featured either.
    assert client.put("/api/cafeteria/featured", json={"itemIds": ["m_kottu"]}, headers=caf).status_code == 409
    sql("UPDATE menu_items SET stock = 5, price = 1234 WHERE id = 'm_kottu'")
    [item] = client.get("/api/vendors/v_cc/featured").get_json()
    assert item["itemId"] == "m_kottu" and item["item"]["price"] == 1234  # today's price


def test_featured_shows_on_the_right_page_and_ads_stay_separate(client, caf, caf2, sql):
    client.put("/api/cafeteria/featured", json={"itemIds": ["m_kottu"]}, headers=caf)
    client.put("/api/cafeteria/featured", json={"itemIds": ["m_choco"]}, headers=caf2)
    assert [i["itemId"] for i in client.get("/api/vendors/v_cc/featured").get_json()] == ["m_kottu"]
    assert [i["itemId"] for i in client.get("/api/vendors/v_fc/featured").get_json()] == ["m_choco"]
    assert live(client) == [] and sql("SELECT COUNT(*) n FROM explore_ads")[0]["n"] == 0


def test_featured_photo_is_4_by_3_and_optional(client, caf):
    client.put("/api/cafeteria/featured", json={"itemIds": ["m_kottu"]}, headers=caf)
    url = "/api/cafeteria/featured/m_kottu/image"
    bad = client.put(url, data={"image": (io.BytesIO(png(1200, 675)), "f.png")}, headers=caf, content_type="multipart/form-data")
    assert bad.status_code == 400 and "4:3" in bad.get_json()["error"]
    ok = client.put(url, data={"image": (io.BytesIO(png(800, 600)), "f.png")}, headers=caf, content_type="multipart/form-data")
    assert ok.status_code == 200
    item = ok.get_json()["items"][0]
    assert item["customImage"] and item["imageUrl"].startswith("/media/featured/")
    assert client.get("/api" + item["imageUrl"]).status_code == 200
    cleared = client.delete(url, headers=caf).get_json()["items"][0]
    assert cleared["customImage"] is False and not cleared["imageUrl"].startswith("/media/featured/")
    # Photo only for a featured food of my own.
    res = client.put("/api/cafeteria/featured/m_rice_curry/image", data={"image": (io.BytesIO(png(800, 600)), "f.png")},
                     headers=caf, content_type="multipart/form-data")
    assert res.status_code == 404


def test_deleting_a_menu_item_removes_it_from_featured(client, caf, sql):
    sql("""INSERT INTO menu_items (id, vendor_id, name, slug, category, price, stock, available)
           VALUES ('m_tmp', 'v_cc', 'Temp', 'temp', 'Snacks', 200, 10, TRUE)""")
    client.put("/api/cafeteria/featured", json={"itemIds": ["m_tmp"]}, headers=caf)
    assert client.delete("/api/cafeteria/menu/m_tmp", headers=caf).status_code in (200, 204)
    assert sql("SELECT COUNT(*) n FROM vendor_featured_items")[0]["n"] == 0
