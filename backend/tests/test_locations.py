"""GET /api/locations reads campus_locations (migration 003) from MariaDB."""


def test_lists_active_locations_in_map_order(client):
    res = client.get("/api/locations")
    assert res.status_code == 200
    data = res.get_json()
    assert [p["id"] for p in data] == ["p1", "p2", "p3", "g2", "p4", "lp", "p5", "fm", "bl", "ss", "gb"]
    # Same MapPoint shape and values the frontend used to hardcode.
    assert data[0] == {
        "id": "p1", "name": "Central Canteen", "kind": "cafeteria", "x": 38, "y": 42,
        "aliases": [], "showOnMap": True, "matchPriority": 90, "vendorId": "v_cc",
    }
    assert data[4]["name"] == "Library steps" and data[4]["aliases"] == ["library"]
    assert "vendorId" not in data[4]
    assert [p["id"] for p in data if p["showOnMap"]] == ["p1", "p2", "p3", "p4", "p5"]


def test_filters_by_kind(client):
    pickup = client.get("/api/locations?kind=pickup").get_json()
    assert {p["kind"] for p in pickup} == {"pickup"}
    assert [p["id"] for p in pickup] == ["p3", "g2", "p4", "lp", "p5", "fm"]
    assert client.get("/api/locations?kind=nope").status_code == 400


def test_reads_the_latest_rows(client, sql):
    sql("INSERT INTO campus_locations (id, name, kind, x, y, sort_order) VALUES ('p9', 'Main Gym', 'pickup', 12.5, 30, 55)")
    sql("UPDATE campus_locations SET active = FALSE WHERE id = 'p5'")
    sql("UPDATE campus_locations SET x = 40 WHERE id = 'p1'")
    data = {p["id"]: p for p in client.get("/api/locations").get_json()}
    assert data["p9"]["x"] == 12.5 and data["p9"]["name"] == "Main Gym"
    assert "p5" not in data
    assert data["p1"]["x"] == 40


def test_clear_error_when_the_migration_has_not_run(client, sql):
    sql("DROP TABLE saved_addresses")  # added later (migration 007) and points at campus_locations
    sql("DROP TABLE campus_locations")
    res = client.get("/api/locations")
    assert res.status_code == 503
    assert "migrate.py" in res.get_json()["error"]
