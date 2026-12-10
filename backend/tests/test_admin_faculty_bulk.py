"""Faculty for student customers, the email rule on approvals, resend, bulk approve and user filters."""
import io

from conftest import PDF, confirm_email, login
from test_register import post, rider_form


def student_form(**over):
    form = {
        "role": "customer", "name": "Eng Student", "email": "eng.student@sjp.ac.lk", "password": "secret12",
        "idNumber": "EN/2026/001", "customerSubRole": "student", "faculty": "engineering",
        "verificationDoc": (io.BytesIO(PDF), "id.pdf"), "verificationDocKind": "Student ID Card / Record Book",
    }
    form.update(over)
    return {k: v for k, v in form.items() if v is not None}


def staff_form(sub_role="academic", **over):
    form = {
        "role": "customer", "name": "Staff Member", "email": "staff.member@sjp.ac.lk", "password": "secret12",
        "idNumber": "AC-999", "customerSubRole": sub_role, "extra": "Department of Chemistry",
        "verificationDoc": (io.BytesIO(PDF), "letter.pdf"), "verificationDocKind": "Appointment letter",
    }
    form.update(over)
    return {k: v for k, v in form.items() if v is not None}


def cafeteria_form(**over):
    form = {
        "role": "cafeteria", "name": "Test Kiosk", "email": "kiosk@sjp.ac.lk", "password": "secret12",
        "extra": "Owner: A. Owner",
        "verificationDoc": (io.BytesIO(PDF), "tender.pdf"), "verificationDocKind": "Tender",
        "verificationDoc2": (io.BytesIO(PDF), "food.pdf"), "verificationDocKind2": "Food handling",
    }
    form.update(over)
    return form


def app_id(sql, email):
    [row] = sql(
        "SELECT a.id FROM verification_applications a JOIN users u ON u.id = a.user_id "
        "WHERE u.email = %s AND a.verification_status = 'pending'", (email,))
    return row["id"]


def approvals(client, admin_headers):
    return {a["id"]: a for a in client.get("/api/admin/approvals", headers=admin_headers).get_json()}


# ------------------------------------------------------------ migration
def test_migration_adds_a_nullable_faculty_column(fresh_db, sql):
    [col] = sql("SELECT IS_NULLABLE, DATA_TYPE FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'faculty'")
    assert col["IS_NULLABLE"] == "YES" and col["DATA_TYPE"] == "varchar"
    # Existing accounts are untouched: nobody has a faculty yet, and seeded students still sign in.
    assert sql("SELECT COUNT(*) n FROM users WHERE faculty IS NOT NULL")[0]["n"] == 0


def test_existing_student_without_a_faculty_still_signs_in(client):
    res = login(client, "customer", "mira.demo@example.edu", customerSubRole="student")
    assert res.status_code == 200
    assert "faculty" not in res.get_json()["user"]


# ------------------------------------------------------------ registration
def test_student_registration_needs_a_faculty_from_the_list(client, sql):
    res = post(client, student_form(faculty=None))
    assert res.status_code == 400 and res.get_json()["error"] == "Choose your faculty."
    res = post(client, student_form(faculty="Faculty of Magic"))
    assert res.status_code == 400 and res.get_json()["error"] == "Choose a faculty from the list."
    assert sql("SELECT COUNT(*) n FROM users WHERE email='eng.student@sjp.ac.lk'")[0]["n"] == 0

    assert post(client, student_form()).status_code == 201
    assert sql("SELECT faculty FROM users WHERE email='eng.student@sjp.ac.lk'") == [{"faculty": "engineering"}]


def test_other_account_types_need_no_faculty_and_never_store_one(client, sql):
    assert post(client, staff_form("academic")).status_code == 201
    assert post(client, staff_form("non-academic", email="ops.member@sjp.ac.lk", idNumber="NA-1",
                                    faculty="engineering")).status_code == 201
    assert post(client, rider_form(faculty="engineering")).status_code == 201
    assert post(client, cafeteria_form()).status_code == 201
    rows = sql("SELECT email, faculty FROM users WHERE email IN (%s, %s, %s, %s)",
               ("staff.member@sjp.ac.lk", "ops.member@sjp.ac.lk", "test.rider@sjp.ac.lk", "kiosk@sjp.ac.lk"))
    assert len(rows) == 4 and {r["faculty"] for r in rows} == {None}


def test_reapplying_student_updates_the_faculty(client, sql, admin_headers):
    assert post(client, student_form()).status_code == 201
    confirm_email(client, sql, "eng.student@sjp.ac.lk")
    client.post(f"/api/admin/approvals/{app_id(sql, 'eng.student@sjp.ac.lk')}", json={"status": "rejected"},
                headers=admin_headers)
    assert post(client, student_form(faculty="computing")).status_code == 201
    assert sql("SELECT faculty FROM users WHERE email='eng.student@sjp.ac.lk'") == [{"faculty": "computing"}]


# ------------------------------------------------------------ approvals list and email rule
def test_approvals_list_shows_faculty_and_email_state(client, sql, admin_headers):
    assert post(client, student_form()).status_code == 201
    listed = approvals(client, admin_headers)[app_id(sql, "eng.student@sjp.ac.lk")]
    assert listed["faculty"] == "engineering" and listed["emailVerified"] is False
    assert listed["customerSubRole"] == "student" and listed["verificationStatus"] == "pending"
    # Seeded applications count as confirmed (migration 004).
    assert approvals(client, admin_headers)["app_rid_1"]["emailVerified"] is True


def test_unverified_applicant_cannot_be_approved_but_can_be_rejected(client, sql, admin_headers):
    assert post(client, student_form()).status_code == 201
    aid = app_id(sql, "eng.student@sjp.ac.lk")
    res = client.post(f"/api/admin/approvals/{aid}", json={"status": "approved"}, headers=admin_headers)
    assert res.status_code == 409 and "not confirmed their email" in res.get_json()["error"]
    assert sql("SELECT COUNT(*) n FROM wallets w JOIN users u ON u.id = w.user_id WHERE u.email='eng.student@sjp.ac.lk'")[0]["n"] == 0

    res = client.post(f"/api/admin/approvals/{aid}", json={"status": "rejected"}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["verificationStatus"] == "rejected"


def test_individual_approval_after_email_confirmation(client, sql, admin_headers):
    assert post(client, student_form()).status_code == 201
    confirm_email(client, sql, "eng.student@sjp.ac.lk")
    aid = app_id(sql, "eng.student@sjp.ac.lk")
    res = client.post(f"/api/admin/approvals/{aid}", json={"status": "approved"}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["verificationStatus"] == "approved"
    assert res.get_json()["faculty"] == "engineering"
    again = client.post(f"/api/admin/approvals/{aid}", json={"status": "rejected"}, headers=admin_headers)
    assert again.status_code == 409
    res = login(client, "customer", "eng.student@sjp.ac.lk", "secret12", customerSubRole="student")
    assert res.status_code == 200 and res.get_json()["user"]["faculty"] == "engineering"


# ------------------------------------------------------------ resend
def test_admin_can_resend_the_confirmation_email(client, sql, admin_headers):
    assert post(client, student_form()).status_code == 201
    aid = app_id(sql, "eng.student@sjp.ac.lk")
    # Just sent at registration: wait a moment before another.
    assert client.post(f"/api/admin/approvals/{aid}/resend-verification", headers=admin_headers).status_code == 429
    sql("UPDATE email_verifications SET created_at = created_at - INTERVAL 5 MINUTE")
    before = sql("SELECT COUNT(*) n FROM email_outbox WHERE kind='verify_email'")[0]["n"]
    res = client.post(f"/api/admin/approvals/{aid}/resend-verification", headers=admin_headers)
    assert res.status_code == 200 and res.get_json() == {"ok": True, "email": "eng.student@sjp.ac.lk"}
    assert sql("SELECT COUNT(*) n FROM email_outbox WHERE kind='verify_email'")[0]["n"] == before + 1
    assert sql("SELECT COUNT(*) n FROM system_logs WHERE message LIKE 'Admin resent the confirmation email to eng.student%%'")[0]["n"] == 1
    # The new link works, and resending to a confirmed applicant is refused.
    confirm_email(client, sql, "eng.student@sjp.ac.lk")
    res = client.post(f"/api/admin/approvals/{aid}/resend-verification", headers=admin_headers)
    assert res.status_code == 409 and "already confirmed" in res.get_json()["error"]
    assert client.post("/api/admin/approvals/nope/resend-verification", headers=admin_headers).status_code == 404


# ------------------------------------------------------------ bulk approval
def test_bulk_approve_only_processes_eligible_applicants(client, sql, admin_headers):
    assert post(client, student_form()).status_code == 201  # not confirmed
    unverified = app_id(sql, "eng.student@sjp.ac.lk")
    sql("UPDATE verification_applications SET verification_status='rejected' WHERE id='app_cus_ac'")  # already decided
    ids = ["app_cus_pending", "app_rid_1", unverified, "app_cus_ac", "missing", "app_rid_1"]
    res = client.post("/api/admin/approvals/bulk", json={"ids": ids}, headers=admin_headers)
    assert res.status_code == 200
    body = res.get_json()
    assert {a["id"] for a in body["approved"]} == {"app_cus_pending", "app_rid_1"}
    reasons = {s["id"]: s["reason"] for s in body["skipped"]}
    assert set(reasons) == {unverified, "app_cus_ac", "missing"}
    assert "not confirmed their email" in reasons[unverified] and "already rejected" in reasons["app_cus_ac"]

    states = {r["id"]: r["verification_status"] for r in sql(
        "SELECT id, verification_status FROM users WHERE id IN ('u_cus_pending', 'u_cou_pending')")}
    assert states == {"u_cus_pending": "approved", "u_cou_pending": "approved"}
    assert sql("SELECT verification_status FROM users WHERE email='eng.student@sjp.ac.lk'") == [{"verification_status": "pending"}]
    # Audit log: one line per decision plus one line for the bulk action.
    [bulk] = sql("SELECT message FROM system_logs WHERE message LIKE 'Admin bulk-approved%%'")
    assert bulk["message"].startswith("Admin bulk-approved 2 of 5 applications (by admin@jeats.lk): ")
    assert "Nimal Jay" in bulk["message"] and "Kasun Dias" in bulk["message"]
    assert sql("SELECT COUNT(*) n FROM system_logs WHERE message LIKE '%%(by admin@jeats.lk, bulk)'")[0]["n"] == 2


def test_bulk_approve_validates_input_and_is_admin_only(client, admin_headers, customer_headers):
    for body in ({}, {"ids": []}, {"ids": "app_rid_1"}, {"ids": [1]}, {"ids": [f"a{i}" for i in range(201)]}):
        assert client.post("/api/admin/approvals/bulk", json=body, headers=admin_headers).status_code == 400
    assert client.post("/api/admin/approvals/bulk", json={"ids": ["app_rid_1"]}, headers=customer_headers).status_code == 403


def test_bulk_approve_with_nothing_eligible_writes_no_bulk_log(client, sql, admin_headers):
    res = client.post("/api/admin/approvals/bulk", json={"ids": ["missing"]}, headers=admin_headers)
    assert res.status_code == 200 and res.get_json()["approved"] == []
    assert sql("SELECT COUNT(*) n FROM system_logs WHERE message LIKE 'Admin bulk-approved%%'")[0]["n"] == 0


# ------------------------------------------------------------ counts
def test_pending_counts_split_ready_and_awaiting_email(client, sql, admin_headers):
    base = client.get("/api/admin/stats", headers=admin_headers).get_json()["pendingApplications"]
    assert base == {"courier": 1, "cafeteria": 1, "customer": 2, "awaitingEmail": 0}
    assert post(client, student_form()).status_code == 201
    s = client.get("/api/admin/stats", headers=admin_headers).get_json()["pendingApplications"]
    assert s["customer"] == 2 and s["awaitingEmail"] == 1
    confirm_email(client, sql, "eng.student@sjp.ac.lk")
    s = client.get("/api/admin/stats", headers=admin_headers).get_json()["pendingApplications"]
    assert s["customer"] == 3 and s["awaitingEmail"] == 0


# ------------------------------------------------------------ users filters
def test_users_list_filters_by_category_and_faculty(client, sql, admin_headers):
    assert post(client, student_form()).status_code == 201
    assert post(client, student_form(email="cs.student@sjp.ac.lk", idNumber="CS/1", faculty="computing")).status_code == 201

    def emails(qs):
        res = client.get(f"/api/admin/users?{qs}", headers=admin_headers)
        assert res.status_code == 200
        return {u["email"] for u in res.get_json()}

    assert emails("faculty=engineering") == {"eng.student@sjp.ac.lk"}
    assert emails("faculty=computing") == {"cs.student@sjp.ac.lk"}
    # Students from before the faculty field: "none".
    assert emails("faculty=none") == {"mira.demo@example.edu", "nimal.pending@sjp.ac.lk"}
    assert emails("role=customer&customerSubRole=academic") == {"anika.staff@sjp.ac.lk", "meera.academic@sjp.ac.lk"}
    assert emails("role=courier&verification=pending") == {"kasun.rider@sjp.ac.lk"}
    assert "eng.student@sjp.ac.lk" in emails("faculty=unknown-code")  # unknown codes are ignored, not an error

    users = {u["email"]: u for u in client.get("/api/admin/users", headers=admin_headers).get_json()}
    assert users["eng.student@sjp.ac.lk"]["emailVerified"] is False
    assert users["eng.student@sjp.ac.lk"]["faculty"] == "engineering"
    assert users["mira.demo@example.edu"]["emailVerified"] is True
    csv = client.get("/api/admin/users?format=csv&faculty=engineering", headers=admin_headers).get_data(as_text=True)
    assert "Faculty" in csv.splitlines()[0] and "Faculty of Engineering" in csv
