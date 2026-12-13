"""The ten demo canteens (backend/demo_canteens.py) and migration 019 (vendors.archived_at).

The script replaces the old demo cafeterias with ten canteens, each with its
own sign-in account and menu. Old cafeterias are retired (hidden), never
deleted, so orders, payments and ledger rows keep working.
"""
import pytest

import demo_canteens as demo
import migrate
from conftest import SERVER, TEST_DB, login

TEN = {"Open Canteen", "Raahula Canteen", "Aluth Kalekade Canteen", "Gym Canteen", "Sky Canteen", "Walla Canteen",
       "Suziko", "Green Cafe Canteen", "StartupHub Grind Cafe", "Hela Bojuna Canteen"}
OLD = {"Central Canteen", "Faculty Café", "The Burger Lab", "Slice Society", "Green Bowl Café"}


def _money():
    import pymysql

    conn = pymysql.connect(**SERVER, database=TEST_DB, charset="utf8mb4")
    try:
        return migrate.money_snapshot(conn)
    finally:
        conn.close()


@pytest.fixture()
def setup(app):
    """Run the demo canteen setup once on the fresh test database; returns its report."""
    from db import transaction

    with app.app_context():
        with transaction() as tx:
            return demo.apply(tx, log=lambda _m: None)


def _menu(sql, vendor_id):
    return {r["name"]: int(r["price"]) for r in sql("SELECT name, price FROM menu_items WHERE vendor_id = %s", (vendor_id,))}


def _auth(client, identifier):
    res = login(client, "cafeteria", identifier)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


def test_migration_019_only_adds_a_column(app, sql):
    assert sql("SELECT COUNT(*) n FROM vendors WHERE archived_at IS NOT NULL")[0]["n"] == 0
    assert sql("SELECT status FROM schema_migrations WHERE version = 19") == [{"status": "applied"}]


def test_exactly_the_ten_canteens_are_listed(client, setup, sql):
    names = {v["name"] for v in client.get("/api/vendors").get_json()}
    assert names == TEN
    assert set(setup["retired"]) == OLD
    # Retired, not deleted: the rows and their history are still there.
    assert {r["name"] for r in sql("SELECT name FROM vendors WHERE archived_at IS NOT NULL")} == OLD
    assert sql("SELECT vendor_id FROM orders WHERE id = 'JE-1042'") == [{"vendor_id": "v_cc"}]
    assert client.get("/api/vendors/v_cc").status_code == 200  # order history can still show the name


def test_customer_menu_shows_only_the_ten_canteens_food(client, setup, sql):
    menu = client.get("/api/menu").get_json()
    assert {m["vendorId"] for m in menu} == set(demo.CANTEEN_IDS)
    assert len(menu) == sum(len(items) for items in demo.MENUS.values()) == 127
    # Old items are hidden and can't be ordered, but still open from order history.
    assert sql("SELECT COUNT(*) n FROM menu_items WHERE vendor_id = 'v_cc' AND available = TRUE")[0]["n"] == 0
    assert client.get("/api/menu/m_kottu").status_code == 200
    assert all(m["vendorId"] in demo.CANTEEN_IDS for m in client.get("/api/menu/m_open_rolls/related").get_json())


def test_standard_menus_and_prices(setup, sql):
    standard = {"Chicken Rice": 250, "Fish Rice (Malu Rice)": 120, "Egg Rice": 130, "Vegetable Rice": 90, "Sawan": 1000,
                "Bun": 40, "Egg Bun": 80, "Plain Tea": 30, "Ginger Tea": 40, "Rolls": 100}
    for vid in ("v_open", "v_raahula", "v_aluth"):
        assert _menu(sql, vid) == {**standard, "Indiappa (String Hoppers)": 100}
    assert _menu(sql, "v_gym") == standard  # no Indiappa at Gym Canteen


def test_sky_and_walla_are_ten_rupees_more(setup, sql):
    walla = _menu(sql, "v_walla")
    assert walla == {n: p + 10 for n, p in _menu(sql, "v_gym").items()}
    assert walla["Chicken Rice"] == 260 and walla["Fish Rice (Malu Rice)"] == 130 and walla["Rolls"] == 110
    sky = _menu(sql, "v_sky")
    extra = {"Plain Bun", "Fish Bun", "Vegetable Bun", "Curry Bun"}
    assert {k: v for k, v in sky.items() if k not in extra} == {k: v for k, v in walla.items() if k != "Bun"}
    assert sky["Plain Bun"] == walla["Bun"] == 50
    assert {"Egg Bun", "Fish Bun", "Vegetable Bun", "Curry Bun", "Plain Bun"} <= set(sky)
    assert (sky["Fish Bun"], sky["Vegetable Bun"], sky["Curry Bun"], sky["Egg Bun"]) == (90, 70, 80, 90)


def test_suziko_is_a_different_premium_menu(setup, sql):
    suziko = _menu(sql, "v_suziko")
    assert {"Idli", "Dosa", "Masala Dosa", "Parotta", "Roti", "Egg Bun", "Fish Bun", "Curry Bun", "Vegetable Bun",
            "Chicken Sandwich", "Ice Cream", "Rolls", "Plain Tea", "Ginger Tea"} <= set(suziko)
    assert not {"Chicken Rice", "Egg Rice", "Vegetable Rice", "Sawan"} & set(suziko)
    standard = _menu(sql, "v_open")
    for name in ("Egg Bun", "Rolls", "Plain Tea", "Ginger Tea"):
        assert suziko[name] == standard[name] + 20
    assert suziko["Rolls"] == 120


def test_green_cafe_menu(setup, sql):
    green = _menu(sql, "v_green")
    assert {"Chicken Kottu", "Cheese Kottu", "Vegetable Cheese Kottu", "Vegetable Kottu", "Egg Kottu", "Sawan",
            "Chicken Rice", "Egg Rice", "Vegetable Rice", "Fish Rice", "Rolls", "Plain Tea", "Ginger Tea"} <= set(green)
    assert not any("mutton" in n.lower() or "beef" in n.lower() for n in green)
    standard = _menu(sql, "v_open")
    assert green["Chicken Rice"] > standard["Chicken Rice"] and green["Rolls"] > 110  # premium


def test_grind_cafe_is_suziko_light_and_ten_rupees_less(setup, sql):
    grind, suziko = _menu(sql, "v_grind"), _menu(sql, "v_suziko")
    assert not {"Idli", "Dosa", "Masala Dosa", "Parotta", "Roti", "Medu Vada", "Uttapam"} & set(grind)
    shared = set(grind) & set(suziko)
    assert {"Egg Bun", "Fish Bun", "Chicken Sandwich", "Ice Cream", "Rolls", "Plain Tea", "Ginger Tea"} <= shared
    for name in shared:
        assert grind[name] == suziko[name] - 10, name
    assert {"Plain Bun", "Milk Tea", "Black Coffee", "Milk Coffee", "Iced Coffee"} <= set(grind)


def test_grind_cafe_opens_3pm_to_7pm_by_default(setup, sql):
    hours = {r["id"]: (r["opens_at"], r["closes_at"]) for r in sql("SELECT id, opens_at, closes_at FROM vendors")}
    assert hours["v_grind"] == ("3:00 PM", "7:00 PM")
    assert hours["v_open"] == hours["v_hela"] == ("6:00 AM", "8:00 PM")


def test_hela_bojuna_is_open_canteen_plus_twenty(setup, sql):
    hela, open_ = _menu(sql, "v_hela"), _menu(sql, "v_open")
    assert hela == {name: price + 20 for name, price in open_.items()}
    assert hela["Chicken Rice"] == 270 and hela["Indiappa (String Hoppers)"] == 120


def test_every_canteen_has_rolls(setup, sql):
    rolls = {r["vendor_id"]: int(r["price"]) for r in sql("SELECT vendor_id, price FROM menu_items WHERE name = 'Rolls'")}
    assert rolls == {"v_open": 100, "v_raahula": 100, "v_aluth": 100, "v_gym": 100, "v_sky": 110, "v_walla": 110,
                     "v_suziko": 120, "v_green": 150, "v_grind": 110, "v_hela": 120}


def test_all_ten_accounts_sign_in_with_their_username(client, setup, sql):
    hashes = set()
    for c in demo.CANTEENS:
        h = _auth(client, c.username)
        vendor = client.get("/api/cafeteria/vendor", headers=h).get_json()
        assert vendor["id"] == c.id and vendor["name"] == c.name
        [row] = sql("SELECT password_hash, role, vendor_id FROM users WHERE id = %s", (demo.user_id(c),))
        assert row["role"] == "cafeteria" and row["vendor_id"] == c.id
        assert "demo123" not in row["password_hash"] and row["password_hash"].split(":")[0] in ("pbkdf2", "scrypt")
        hashes.add(row["password_hash"])
    assert len(hashes) == 10  # each with its own salt
    assert login(client, "cafeteria", "opencanteen", password="wrong").status_code == 401


def test_a_canteen_manages_only_its_own_food(client, setup, sql):
    h = _auth(client, "opencanteen")
    mine = {m["id"] for m in client.get("/api/cafeteria/menu", headers=h).get_json()}
    assert mine == {demo.item_id("v_open", f) for f in demo.MENUS["v_open"]}
    assert client.patch("/api/cafeteria/inventory/m_sky_rolls", json={"price": 1}, headers=h).status_code == 404
    assert client.patch("/api/cafeteria/inventory/m_open_rolls", json={"price": 105}, headers=h).status_code == 200
    assert _menu(sql, "v_sky")["Rolls"] == 110


def test_old_cafeteria_accounts_are_suspended_unless_orders_are_open(client, setup):
    assert login(client, "cafeteria", "cafe@sjp.ac.lk").status_code == 403
    # Central Canteen still has two open orders, so its account stays usable to finish them.
    assert "canteen@sjp.ac.lk" in " ".join(setup["kept_for_open_orders"])
    assert login(client, "cafeteria", "canteen@sjp.ac.lk").status_code == 200


def test_running_again_changes_nothing_and_keeps_edits(app, setup, sql):
    from db import transaction

    sql("UPDATE menu_items SET price = 260 WHERE id = 'm_open_chicken_rice'")
    before = sql("SELECT COUNT(*) n FROM menu_items")[0]["n"], sql("SELECT COUNT(*) n FROM users")[0]["n"]
    with app.app_context():
        with transaction() as tx:
            again = demo.apply(tx, log=lambda _m: None)
    assert again["vendors_added"] == again["users_added"] == again["retired"] == [] and again["items_added"] == 0
    assert (sql("SELECT COUNT(*) n FROM menu_items")[0]["n"], sql("SELECT COUNT(*) n FROM users")[0]["n"]) == before
    assert _menu(sql, "v_open")["Chicken Rice"] == 260
    with app.app_context():
        from db import query
        assert demo.check(query) == []


def test_no_money_table_changes(app):
    from db import transaction

    before = _money()
    with app.app_context():
        with transaction() as tx:
            demo.apply(tx, log=lambda _m: None)
    assert _money() == before


def test_photos_point_at_bundled_files(setup, sql):
    for r in sql("SELECT image_url FROM menu_items WHERE vendor_id IN ('v_open', 'v_suziko', 'v_green')"):
        url = r["image_url"]
        assert url is None or (url.startswith("/images/menu/") and (demo.PHOTO_DIR / url.rsplit("/", 1)[1]).is_file())


def test_menu_can_be_listed_for_one_canteen(client, setup):
    """Explore Food's canteen picker: GET /menu?vendor= returns only that canteen's food."""
    for vid in demo.CANTEEN_IDS:
        menu = client.get(f"/api/menu?vendor={vid}").get_json()
        assert menu and {m["vendorId"] for m in menu} == {vid}
        assert len(menu) == len(demo.MENUS[vid])
    suziko = client.get("/api/menu?vendor=v_suziko").get_json()
    assert [m["name"] for m in suziko if "dosa" in m["name"].lower()] == ["Dosa", "Masala Dosa"]
    assert {m["price"] for m in suziko if m["name"] == "Egg Bun"} == {100}
    # Combines with the dietary filter; a retired or unknown canteen lists nothing.
    veg = client.get("/api/menu?vendor=v_green&diet=vegetarian").get_json()
    assert veg and all(m["vendorId"] == "v_green" and "vegetarian" in m["dietTags"] for m in veg)
    assert client.get("/api/menu?vendor=v_cc").get_json() == []
    assert client.get("/api/menu?vendor=nope").get_json() == []


def test_demo_ratings_are_stable_and_within_range(app, client, setup, sql):
    menu = client.get("/api/menu").get_json()
    ratings = {m["id"]: m["rating"] for m in menu}
    assert all(4.1 <= r <= 5.0 for r in ratings.values()), ratings
    assert len(set(ratings.values())) > 5  # varied, not 5.0 everywhere
    # Demonstration ratings come with no made-up reviews.
    assert all(m["reviewCount"] == 0 for m in menu)
    assert sql("SELECT COUNT(*) n FROM reviews WHERE item_id LIKE 'm\\_open\\_%'")[0]["n"] == 0
    assert ratings["m_suziko_dosa"] == demo.demo_rating("v_suziko", demo.SUZIKO[1])
    # Same values on the next request and after running the setup again.
    from db import transaction

    with app.app_context():
        with transaction() as tx:
            demo.apply(tx, log=lambda _m: None)
    assert {m["id"]: m["rating"] for m in client.get("/api/menu").get_json()} == ratings


def test_demo_rating_never_overwrites_a_real_rating(app, setup, sql):
    """Items with a genuine review keep it; items rated 0 (older setup runs) get their demo rating."""
    from db import transaction

    sql("UPDATE menu_items SET rating = 3.0, review_count = 1 WHERE id = 'm_green_chicken_kottu'")
    sql("""INSERT INTO reviews (id, item_id, user_id, author_name, rating, body, verified, created_at)
           VALUES ('r_real', 'm_green_egg_kottu', 'u_cus', 'Real C.', 3, 'Okay.', FALSE, NOW())""")
    sql("UPDATE menu_items SET rating = 0 WHERE id IN ('m_green_egg_kottu', 'm_sky_egg_bun')")
    with app.app_context():
        with transaction() as tx:
            report = demo.apply(tx, log=lambda _m: None)
    assert report["demo_ratings_set"] == 1
    got = {r["id"]: float(r["rating"]) for r in sql(
        "SELECT id, rating FROM menu_items WHERE id IN ('m_green_chicken_kottu', 'm_green_egg_kottu', 'm_sky_egg_bun')")}
    assert got["m_green_chicken_kottu"] == 3.0
    assert got["m_green_egg_kottu"] == 0.0  # has a real review behind it: left alone
    assert 4.1 <= got["m_sky_egg_bun"] <= 5.0


def test_first_real_review_replaces_the_demo_rating(client, setup, customer_headers, sql):
    # Reviews need a completed order with the meal: give the customer one.
    sql("""INSERT INTO orders (id, customer_id, vendor_id, status, fulfillment, payment_method, payment_status, total,
                               delivery_fee, discount, created_at)
           SELECT 'JE-9001', 'u_cus', vendor_id, 'delivered', 'pickup', 'wallet', 'paid', price, 0, 0, UTC_TIMESTAMP()
           FROM menu_items WHERE id = 'm_open_rolls'""")
    sql("""INSERT INTO order_lines (order_id, item_id, qty, unit_price) SELECT 'JE-9001', id, 1, price
           FROM menu_items WHERE id = 'm_open_rolls'""")
    res = client.post("/api/menu/m_open_rolls/reviews", json={"rating": 3, "body": "A bit cold today."}, headers=customer_headers)
    assert res.status_code == 201, res.get_json()
    item = client.get("/api/menu/m_open_rolls").get_json()
    assert (item["rating"], item["reviewCount"]) == (3.0, 1)


def _add_cafeteria(sql, vid, name, uid, mail, archived=False):
    """A cafeteria as an admin approval creates it: a vendor listing, one menu item and its sign-in."""
    sql("INSERT INTO vendors (id, name, location, distance_km, open_now, opens_at, closes_at, queue_length, archived_at) "
        "VALUES (%s, %s, 'University campus', 0.5, %s, '6:00 AM', '8:00 PM', 0, %s)",
        (vid, name, not archived, "2026-12-12 01:00:00" if archived else None))
    sql("INSERT INTO menu_items (id, vendor_id, name, slug, category, description, price, rating, review_count, "
        "prep_min, prep_max, stock, max_per_order, available) VALUES (%s, %s, 'Kiribath', %s, 'Breakfast', 'Milk rice.', "
        "120, 0, 0, 5, 8, 20, 4, %s)", (f"m_{vid}", vid, f"{vid}-kiribath", not archived))
    pw = sql("SELECT password_hash FROM users WHERE id = 'u_cus'")[0]["password_hash"]
    sql("INSERT INTO users (id, name, email, password_hash, role, verification_status, status, vendor_id) "
        "VALUES (%s, %s, %s, %s, 'cafeteria', 'approved', %s, %s)",
        (uid, name, mail, pw, "suspended" if archived else "active", vid))


def test_cafeterias_an_admin_approved_stay_visible(app, client, sql):
    from db import transaction

    _add_cafeteria(sql, "v_new_admin", "Library Kade", "u_caf_new_admin", "library.kade@sjp.ac.lk")
    _add_cafeteria(sql, "v_e2e_test", "E2E Cafe 123", "u_caf_e2e_test", "e2e.cafeteria.123@example.com")
    with app.app_context():
        with transaction() as tx:
            report = demo.apply(tx, log=lambda _m: None)
    assert "Library Kade" not in report["retired"] and "E2E Cafe 123" in report["retired"]
    names = {v["name"] for v in client.get("/api/vendors").get_json()}
    assert names == TEN | {"Library Kade"}
    menu = client.get("/api/menu?vendor=v_new_admin").get_json()
    assert [m["name"] for m in menu] == ["Kiribath"]  # customers can see and order its food
    assert login(client, "cafeteria", "library.kade@sjp.ac.lk").status_code == 200
    with app.app_context():
        assert demo.check(lambda s, p=None: sql(s, p)) == []


def test_a_cafeteria_hidden_by_the_old_script_comes_back(app, client, sql):
    from db import transaction

    _add_cafeteria(sql, "v_lawn_old", "Faculty Lawn Stall", "u_caf_lawn_old", "lawn.old@sjp.ac.lk", archived=True)
    with app.app_context():
        with transaction() as tx:
            report = demo.apply(tx, log=lambda _m: None)
    assert report["restored"] == ["Faculty Lawn Stall"]
    assert "Faculty Lawn Stall" in {v["name"] for v in client.get("/api/vendors").get_json()}
    assert [m["name"] for m in client.get("/api/menu?vendor=v_lawn_old").get_json()] == ["Kiribath"]
    assert login(client, "cafeteria", "lawn.old@sjp.ac.lk").status_code == 200


def test_admin_approved_cafeteria_reaches_explore_food_and_survives_setup(app, client, setup, admin_headers):
    """The whole path: an admin approves a cafeteria, it adds a meal, customers see it,
    and running the demo setup again does not hide it."""
    from db import transaction

    assert client.post("/api/admin/approvals/app_caf_1", json={"status": "approved"},
                       headers=admin_headers).status_code == 200
    vendors = {v["name"]: v for v in client.get("/api/vendors").get_json()}
    assert "Faculty Lawn Stall" in vendors  # listed in the canteen picker straight away
    vid = vendors["Faculty Lawn Stall"]["id"]
    caf = _auth(client, "lawn.stall@sjp.ac.lk")
    res = client.post("/api/cafeteria/menu", headers=caf, json={
        "name": "Kiribath", "category": "Breakfast", "description": "Milk rice with lunu miris.",
        "price": 150, "stock": 20})
    assert res.status_code in (200, 201), res.get_json()
    assert [m["name"] for m in client.get(f"/api/menu?vendor={vid}").get_json()] == ["Kiribath"]
    with app.app_context():
        with transaction() as tx:
            again = demo.apply(tx, log=lambda _m: None)
    assert "Faculty Lawn Stall" not in again["retired"]
    assert "Faculty Lawn Stall" in {v["name"] for v in client.get("/api/vendors").get_json()}
    assert [m["name"] for m in client.get(f"/api/menu?vendor={vid}").get_json()] == ["Kiribath"]
