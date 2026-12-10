"""Campus Events: stall and movie registration, the 24-hour rule, 3:4 images, approvals and emails."""
import io
import struct
import zlib
from datetime import datetime, timedelta

import pytest

from conftest import login

# Fixed campus clock for every test: Thursday 10 December 2026, 10:00 (Asia/Colombo).
NOW = datetime(2026, 12, 10, 10, 0, 0)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    import campus_events

    state = {"now": NOW}
    monkeypatch.setattr(campus_events, "campus_now", lambda: state["now"])

    def set_clock(value: datetime):
        state["now"] = value

    return set_clock


def png(w=1080, h=1440) -> bytes:
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    chunk = struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    return b"\x89PNG\r\n\x1a\n" + chunk + b"\x00" * 32


def jpeg(w=1080, h=1440) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def webp(w=1080, h=1440) -> bytes:
    body = b"VP8X" + struct.pack("<I", 10) + b"\x00\x00\x00\x00" + (w - 1).to_bytes(3, "little") + (h - 1).to_bytes(3, "little")
    return b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP" + body


def form(when: datetime | None = None, end: str | None = None, **over):
    when = when or NOW + timedelta(days=2)
    data = {
        "type": "stall",
        "title": "Computing Society Bake Sale",
        "date": when.strftime("%Y-%m-%d"),
        "startTime": when.strftime("%H:%M"),
        "endTime": end or (when + timedelta(hours=3)).strftime("%H:%M"),
        "location": "Near the Main Library steps",
        "purpose": "Raising money for the annual hackathon.",
        "description": "Cakes, cookies and tea.",
        "faculty": "computing",
        "clubName": "Computing Society",
        "declaration": "true",
    }
    data.update(over)
    return {k: v for k, v in data.items() if v is not None}


def register(client, headers, data=None, image=None, filename="poster.png"):
    data = dict(data or form())
    if image is not None:
        data["image"] = (io.BytesIO(image), filename)
    return client.post("/api/events", data=data, headers=headers, content_type="multipart/form-data")


def emails(sql, kind):
    return sql("SELECT to_email, subject, body_text FROM email_outbox WHERE kind = %s ORDER BY id", (kind,))


# ---------------------------------------------------------------- 24-hour rule
@pytest.mark.parametrize("ahead,ok", [
    (timedelta(hours=24), True),
    (timedelta(hours=24, minutes=1), True),
    (timedelta(hours=23), False),
    (timedelta(hours=23, minutes=59), False),
    (timedelta(hours=1), False),
])
@pytest.mark.parametrize("kind", ["stall", "movie"])
def test_24_hour_rule_for_both_types(client, customer_headers, ahead, ok, kind):
    when = NOW + ahead
    res = register(client, customer_headers, form(when, end="23:30" if when.hour < 23 else "23:59", type=kind,
                                                  title=f"Event {kind} {ahead}"))
    if ok:
        assert res.status_code == 201, res.get_json()
        assert res.get_json()["event"]["status"] == "pending"
    else:
        assert res.status_code == 400
        assert "at least 24 hours" in res.get_json()["error"]
        assert res.get_json()["field"] == "startTime"


def test_rule_uses_start_date_and_time_together(client, customer_headers, clock):
    clock(datetime(2026, 12, 10, 18, 0))
    for hhmm in ("09:00", "17:00", "17:59"):
        res = register(client, customer_headers, form(datetime.fromisoformat(f"2026-12-11T{hhmm}"), end="20:00"))
        assert res.status_code == 400, hhmm
    res = register(client, customer_headers, form(datetime(2026, 12, 11, 18, 0), end="21:00"))
    assert res.status_code == 201, res.get_json()


def test_same_day_and_past_events_are_rejected(client, customer_headers):
    assert register(client, customer_headers, form(NOW + timedelta(hours=4))).status_code == 400
    res = register(client, customer_headers, form(NOW - timedelta(days=1)))
    assert res.status_code == 400 and res.get_json()["field"] == "date"


@pytest.mark.parametrize("over", [
    {"date": "2026-13-01"}, {"date": "tomorrow"}, {"date": ""},
    {"startTime": "25:00"}, {"startTime": "9am"}, {"endTime": ""},
])
def test_invalid_date_or_time_is_rejected(client, customer_headers, over):
    res = register(client, customer_headers, form(**over))
    assert res.status_code == 400


def test_end_must_be_after_start(client, customer_headers):
    res = register(client, customer_headers, form(NOW + timedelta(days=2), end="09:00"))
    assert res.status_code == 400 and res.get_json()["field"] == "endTime"


def test_json_api_request_cannot_bypass_the_rule(client, customer_headers):
    body = form(NOW + timedelta(hours=2))
    res = client.post("/api/events", json=body, headers=customer_headers)
    assert res.status_code == 400
    # Neither can an extra field that looks like an override.
    res = client.post("/api/events", json={**body, "status": "approved", "skipAdvance": True, "bypass": "1"},
                      headers=customer_headers)
    assert res.status_code == 400


def test_rules_endpoint_reports_the_earliest_start(client):
    body = client.get("/api/events/rules").get_json()
    assert body["earliestStart"] == "2026-12-11T10:00:00+05:30"
    assert body["timezone"] == "Asia/Colombo"
    assert body["image"]["ratio"] == "3:4"


# ---------------------------------------------------------------- registration
def test_student_registers_a_stall_from_their_own_account(client, customer_headers, sql):
    res = register(client, customer_headers, form(name="Someone Else", studentId="SJP-0000", email="x@evil.test"),
                   image=png())
    assert res.status_code == 201, res.get_json()
    ev = res.get_json()["event"]
    assert ev["reference"].startswith("STL-") and ev["hasImage"]
    row = sql("SELECT * FROM campus_events WHERE id = %s", (ev["id"],))[0]
    assert row["user_id"] == "u_cus" and row["status"] == "pending" and row["declared_at"]
    assert row["location"] == "Near the Main Library steps"  # free text, kept as typed
    history = sql("SELECT action, actor_id FROM campus_event_history WHERE event_id = %s", (ev["id"],))
    assert history == [{"action": "submitted", "actor_id": "u_cus"}]


def test_student_registers_a_movie(client, customer_headers):
    res = register(client, customer_headers, form(type="movie", title="Interstellar Night", purpose="Club social"),
                   image=jpeg(), filename="poster.jpeg")
    assert res.status_code == 201, res.get_json()
    assert res.get_json()["event"]["reference"].startswith("MOV-")


@pytest.mark.parametrize("field", ["title", "location", "purpose", "faculty", "clubName"])
def test_required_fields(client, customer_headers, field):
    res = register(client, customer_headers, form(**{field: ""}))
    assert res.status_code == 400 and res.get_json()["field"] == field


def test_location_whitespace_only_is_rejected(client, customer_headers):
    assert register(client, customer_headers, form(location="   ")).status_code == 400


def test_every_registration_is_for_a_club(client, customer_headers, sql):
    res = register(client, customer_headers, form(clubName="Rotaract Club of USJ – Photography Wing"))
    assert res.status_code == 201
    assert res.get_json()["event"]["organizer"] == "Rotaract Club of USJ – Photography Wing"
    res = register(client, customer_headers, form(clubName="   ", title="Other"))
    assert res.status_code == 400 and res.get_json()["field"] == "clubName"
    # An old client that still says "individual" is registered as its club.
    res = register(client, customer_headers, form(organizerType="individual", clubName="Gavel Club", title="Solo"))
    assert res.status_code == 201
    row = sql("SELECT organizer_type, club_name FROM campus_events WHERE id = %s", (res.get_json()["event"]["id"],))[0]
    assert row["organizer_type"] == "club" and row["club_name"] == "Gavel Club"


def test_declaration_is_required(client, customer_headers):
    res = register(client, customer_headers, form(declaration="false"))
    assert res.status_code == 400 and res.get_json()["field"] == "declaration"


def test_only_students_can_register(client):
    token = login(client, "customer", "anika.staff@sjp.ac.lk", customerSubRole="academic").get_json()["token"]
    res = register(client, {"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert register(client, {}).status_code == 401


def test_duplicate_registration_is_refused(client, customer_headers):
    assert register(client, customer_headers).status_code == 201
    assert register(client, customer_headers).status_code == 409


def test_location_conflicts_are_reported(client, customer_headers, admin_headers):
    first = register(client, customer_headers).get_json()["event"]
    res = register(client, customer_headers, form(title="Second stall", location="near the main library STEPS"))
    assert [c["reference"] for c in res.get_json()["conflicts"]] == [first["reference"]]
    when = NOW + timedelta(days=2)
    q = f"location=Near the Main Library steps&date={when:%Y-%m-%d}&startTime=11:00&endTime=12:00"
    assert len(client.get(f"/api/events/conflicts?{q}", headers=customer_headers).get_json()) == 2


# ---------------------------------------------------------------- images
@pytest.mark.parametrize("data,name", [(png(), "stall.png"), (jpeg(), "stall.jpg"), (jpeg(), "stall.JPEG"),
                                       (webp(), "stall.webp"), (png(600, 800), "small.png")])
def test_3_by_4_images_are_accepted(client, customer_headers, data, name):
    res = register(client, customer_headers, image=data, filename=name)
    assert res.status_code == 201, res.get_json()


@pytest.mark.parametrize("data,name,msg", [
    (png(1440, 1080), "landscape.png", "3:4"),
    (png(1080, 1080), "square.png", "3:4"),
    (png(1080, 1920), "tall.png", "3:4"),
    (png(150, 200), "tiny.png", "too small"),
    (b"GIF89a" + b"\x00" * 40, "anim.gif", "JPG"),
    (b"%PDF-1.4\n" + b"\x00" * 40, "doc.pdf", "JPG"),
    (png(), "disguised.jpg", "JPG"),
])
def test_bad_images_are_rejected(client, customer_headers, sql, data, name, msg):
    res = register(client, customer_headers, image=data, filename=name)
    assert res.status_code == 400
    assert msg in res.get_json()["error"] and res.get_json()["field"] == "image"
    assert sql("SELECT COUNT(*) AS n FROM campus_events")[0]["n"] == 0


def test_movie_poster_uses_the_same_3_by_4_rule(client, customer_headers):
    assert register(client, customer_headers, form(type="movie"), image=png(1920, 1080)).status_code == 400
    assert register(client, customer_headers, form(type="movie"), image=png(1080, 1440)).status_code == 201


def test_oversized_image_is_rejected(client, customer_headers):
    big = png() + b"\x00" * (5 * 1024 * 1024)
    res = register(client, customer_headers, image=big)
    assert res.status_code in (400, 413)
    assert "5 MB" in res.get_json()["error"]


def test_image_size_reader():
    import uploads

    assert uploads.image_size(png(1080, 1440)) == (1080, 1440)
    assert uploads.image_size(jpeg(810, 1080)) == (810, 1080)
    assert uploads.image_size(webp(1080, 1440)) == (1080, 1440)


def test_pending_image_is_private_until_approved(client, customer_headers, admin_headers):
    ev = register(client, customer_headers, image=png()).get_json()["event"]
    url = f"/api/events/{ev['id']}/image"
    assert client.get(url).status_code == 404
    assert client.get(url, headers=customer_headers).status_code == 200
    assert client.get(url, headers=admin_headers).status_code == 200
    client.post(f"/api/admin/events/{ev['id']}/approve", headers=admin_headers)
    res = client.get(url)
    assert res.status_code == 200 and res.mimetype == "image/png"
    assert res.headers["X-Content-Type-Options"] == "nosniff"


# ---------------------------------------------------------------- approvals
def test_admin_approves_and_event_becomes_public(client, customer_headers, admin_headers, sql):
    ev = register(client, customer_headers).get_json()["event"]
    assert client.get("/api/events").get_json()["upcoming"] == []  # pending is not public
    res = client.post(f"/api/admin/events/{ev['id']}/approve", headers=admin_headers)
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["status"] == "approved" and body["reviewedBy"]
    row = sql("SELECT reviewed_by, reviewed_at FROM campus_events WHERE id = %s", (ev["id"],))[0]
    assert row["reviewed_by"] == "u_adm" and row["reviewed_at"]
    listed = client.get("/api/events").get_json()
    assert [e["id"] for e in listed["upcoming"]] == [ev["id"]] and listed["upcoming"][0]["daysAway"] == 2
    assert "student" not in listed["upcoming"][0]  # no student ID or email in public data
    assert client.post(f"/api/admin/events/{ev['id']}/approve", headers=admin_headers).status_code == 409


def test_rejection_requires_a_reason_and_is_recorded(client, customer_headers, admin_headers, sql):
    ev = register(client, customer_headers).get_json()["event"]
    res = client.post(f"/api/admin/events/{ev['id']}/reject", json={"reason": ""}, headers=admin_headers)
    assert res.status_code == 400 and res.get_json()["field"] == "reason"
    res = client.post(f"/api/admin/events/{ev['id']}/reject", json={"reason": "Location is not available that day."},
                      headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "rejected"
    row = sql("SELECT rejection_reason, reviewed_by, reviewed_at FROM campus_events WHERE id = %s", (ev["id"],))[0]
    assert row["rejection_reason"] == "Location is not available that day." and row["reviewed_by"] == "u_adm"
    listed = client.get("/api/events").get_json()
    assert listed["upcoming"] == [] and listed["today"] == []


def test_non_admin_cannot_approve_or_reject(client, customer_headers):
    ev = register(client, customer_headers).get_json()["event"]
    for action in ("approve", "reject", "cancel", "keep"):
        res = client.post(f"/api/admin/events/{ev['id']}/{action}", json={"reason": "because I can"}, headers=customer_headers)
        assert res.status_code == 403
        assert client.post(f"/api/admin/events/{ev['id']}/{action}").status_code == 401
    assert client.get("/api/admin/events", headers=customer_headers).status_code == 403


def test_admin_list_shows_student_details_and_history(client, customer_headers, admin_headers):
    ev = register(client, customer_headers, form(clubName="Gavel Club"), image=png()).get_json()["event"]
    body = client.get("/api/admin/events?status=pending&type=stall", headers=admin_headers).get_json()
    item = body["items"][0]
    assert item["student"] == {"id": "u_cus", "name": "Mira Sen", "studentId": "SJP-2024-441", "email": "mira.demo@example.edu"}
    assert item["facultyCode"] == "computing" and item["clubName"] == "Gavel Club"
    assert item["purpose"] and item["location"] and item["startTime"] and body["counts"]["pending"] == 1
    client.post(f"/api/admin/events/{ev['id']}/approve", headers=admin_headers)
    detail = client.get(f"/api/admin/events/{ev['id']}", headers=admin_headers).get_json()
    assert [h["action"] for h in detail["history"]] == ["approved", "submitted"]
    history = client.get("/api/admin/events/history", headers=admin_headers).get_json()
    assert history[0]["action"] == "approved" and history[0]["actorRole"] == "admin" and history[0]["actor"]


# ---------------------------------------------------------------- today / upcoming / completion
def _approved(client, customer_headers, admin_headers, when, **over):
    ev = register(client, customer_headers, form(when, **over)).get_json()["event"]
    assert client.post(f"/api/admin/events/{ev['id']}/approve", headers=admin_headers).status_code == 200
    return ev


def test_today_and_upcoming_windows(client, customer_headers, admin_headers, clock):
    a = _approved(client, customer_headers, admin_headers, NOW + timedelta(days=1, hours=2), title="Tomorrow")
    b = _approved(client, customer_headers, admin_headers, NOW + timedelta(days=7), title="In seven days")
    c = _approved(client, customer_headers, admin_headers, NOW + timedelta(days=8), title="Too far")
    d = _approved(client, customer_headers, admin_headers, NOW + timedelta(days=2), title="Movie", type="movie")
    clock(NOW + timedelta(days=1))  # it is now the 11th
    body = client.get("/api/events").get_json()
    assert [e["title"] for e in body["today"]] == ["Tomorrow"]
    assert [e["title"] for e in body["upcoming"]] == ["Movie", "In seven days", "Too far"]  # 1, 6 and 7 days away
    assert [e["daysAway"] for e in body["upcoming"]] == [1, 6, 7]
    assert [e["id"] for e in client.get("/api/events?type=movie").get_json()["upcoming"]] == [d["id"]]
    assert client.get("/api/events?q=seven").get_json()["upcoming"][0]["id"] == b["id"]
    assert len(client.get("/api/events?location=library").get_json()["upcoming"]) == 3
    assert client.get("/api/events?organizer=individual").get_json()["upcoming"] == []
    assert len(client.get("/api/events?organizer=club").get_json()["upcoming"]) == 3
    clock(NOW + timedelta(days=1, hours=6))  # "Tomorrow" ended at 15:00
    body = client.get("/api/events").get_json()
    assert body["today"] == []
    assert a["id"] not in [e["id"] for e in body["upcoming"]] and c["id"]


def test_past_approved_events_become_completed(client, customer_headers, admin_headers, clock, sql):
    ev = _approved(client, customer_headers, admin_headers, NOW + timedelta(days=2))
    clock(NOW + timedelta(days=3))
    client.get("/api/events")
    row = sql("SELECT status, completed_at FROM campus_events WHERE id = %s", (ev["id"],))[0]
    assert row["status"] == "completed" and row["completed_at"]
    assert [h["action"] for h in sql("SELECT action FROM campus_event_history WHERE event_id = %s ORDER BY id", (ev["id"],))] \
        == ["submitted", "approved", "completed"]


# ---------------------------------------------------------------- student management
def test_student_cancels_pending_and_requests_cancel_of_approved(client, customer_headers, admin_headers):
    p = register(client, customer_headers).get_json()["event"]
    res = client.post(f"/api/events/{p['id']}/cancel", json={}, headers=customer_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "cancelled"
    a = _approved(client, customer_headers, admin_headers, NOW + timedelta(days=3), title="Approved one")
    assert client.post(f"/api/events/{a['id']}/cancel", json={}, headers=customer_headers).status_code == 400
    res = client.post(f"/api/events/{a['id']}/cancel", json={"reason": "Our club budget fell through."}, headers=customer_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "approved" and res.get_json()["cancelRequested"]
    listed = client.get("/api/admin/events?status=cancel_requested", headers=admin_headers).get_json()["items"]
    assert [e["id"] for e in listed] == [a["id"]]
    res = client.post(f"/api/admin/events/{a['id']}/cancel", json={}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["status"] == "cancelled"
    mine = client.get("/api/events/mine", headers=customer_headers).get_json()
    assert {e["status"] for e in mine} == {"cancelled"}


def test_students_cannot_touch_someone_elses_registration(client, customer_headers, sql):
    ev = register(client, customer_headers).get_json()["event"]
    sql("""INSERT INTO users (id, name, email, password_hash, role, customer_sub_role, campus_id, id_number,
                              verification_status, status)
           SELECT 'u_cus_2', 'Second Student', 'second@example.edu', password_hash, 'customer', 'student',
                  'SJP-2024-999', 'SJP-2024-999', 'approved', 'active' FROM users WHERE id = 'u_cus'""")
    token = login(client, "customer", "second@example.edu", customerSubRole="student").get_json()["token"]
    other = {"Authorization": f"Bearer {token}"}
    assert client.post(f"/api/events/{ev['id']}/cancel", json={}, headers=other).status_code == 404
    assert client.get("/api/events/mine", headers=other).get_json() == []
    assert sql("SELECT status FROM campus_events WHERE id = %s", (ev["id"],))[0]["status"] == "pending"


# ---------------------------------------------------------------- emails
def test_registration_email_and_admin_notice(client, customer_headers, sql):
    ev = register(client, customer_headers).get_json()["event"]
    sent = emails(sql, "event_received")
    assert len(sent) == 1
    assert sent[0]["to_email"] == "mira.demo@example.edu"
    assert sent[0]["subject"] == "J-Eats – Event Registration Received"
    for part in ("Mira Sen", "Computing Society Bake Sale", "Stall", "Saturday, 12 December 2026",
                 "Near the Main Library steps", ev["reference"], "Pending approval"):
        assert part in sent[0]["body_text"], part
    admin_mail = emails(sql, "event_submitted")
    assert admin_mail and all(ev["reference"] in m["subject"] for m in admin_mail)
    assert sql("SELECT COUNT(*) AS n FROM notifications WHERE role = 'admin' AND type = 'event_submitted'")[0]["n"] == 1


def test_approval_and_rejection_emails_are_sent_once(client, customer_headers, admin_headers, sql):
    import campus_events

    a = register(client, customer_headers).get_json()["event"]
    client.post(f"/api/admin/events/{a['id']}/approve", headers=admin_headers)
    client.post(f"/api/admin/events/{a['id']}/approve", headers=admin_headers)  # double click
    approved = emails(sql, "event_approved")
    assert len(approved) == 1 and approved[0]["subject"] == "J-Eats – Your Event Has Been Approved!"

    r = register(client, customer_headers, form(title="Rejected one")).get_json()["event"]
    client.post(f"/api/admin/events/{r['id']}/reject", json={"reason": "Clashes with exam week."}, headers=admin_headers)
    rejected = emails(sql, "event_rejected")
    assert len(rejected) == 1 and rejected[0]["subject"] == "J-Eats – Event Registration Update"
    assert "Clashes with exam week." in rejected[0]["body_text"]

    # Even if code tried to send the same email again, the claim stops it.
    with client.application.app_context():
        from db import transaction

        with transaction() as tx:
            row = tx.query_one("SELECT * FROM campus_events WHERE id = %s", (a["id"],))
            user = tx.query_one("SELECT * FROM users WHERE id = 'u_cus'")
            assert campus_events.send_email(tx, row, "event_approved", ("s", "t", None), user) is False
    assert len(emails(sql, "event_approved")) == 1


def test_email_failure_does_not_lose_the_registration(client, customer_headers, sql):
    import mailer

    assert register(client, customer_headers).status_code == 201
    with client.application.app_context():
        def boom(_cfg, _msg):
            raise RuntimeError("SMTP down")

        counts = mailer.deliver_due(client.application.config, send=boom)
    assert counts["retry"] >= 1
    assert sql("SELECT COUNT(*) AS n FROM campus_events")[0]["n"] == 1
    assert sql("SELECT status FROM email_outbox WHERE kind = 'event_received'")[0]["status"] == "pending"
