"""Profile pictures: every role can set, replace and remove its own."""
import base64
from pathlib import Path

import pytest

from conftest import PNG, login

JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def data_url(raw: bytes, mime="image/png"):
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def headers(client, role, identifier, **extra):
    res = login(client, role, identifier, **extra)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.mark.parametrize("role,identifier,extra", [
    ("customer", "mira.demo@example.edu", {"customerSubRole": "student"}),
    ("courier", "SJP-2023-118", {}),
    ("cafeteria", "canteen@sjp.ac.lk", {}),
    ("admin", "admin@jeats.lk", {}),
])
def test_every_role_can_set_and_remove_a_profile_picture(client, app, sql, role, identifier, extra):
    h = headers(client, role, identifier, **extra)
    assert "avatarUrl" not in client.get("/api/auth/me", headers=h).get_json()

    res = client.put("/api/auth/me/avatar", json={"image": data_url(PNG)}, headers=h)
    assert res.status_code == 200, res.get_json()
    url = res.get_json()["avatarUrl"]
    assert url.startswith("/media/avatars/") and url.endswith(".png")
    assert client.get("/api/auth/me", headers=h).get_json()["avatarUrl"] == url
    photo = client.get("/api" + url)
    assert photo.status_code == 200 and photo.data == PNG and photo.mimetype == "image/png"
    first = Path(app.config["UPLOAD_FOLDER"]) / "avatars" / url.rsplit("/", 1)[-1]
    assert first.read_bytes() == PNG

    # Replacing it deletes the old file.
    res = client.put("/api/auth/me/avatar", json={"image": data_url(JPG, "image/jpeg")}, headers=h)
    assert res.status_code == 200
    second = res.get_json()["avatarUrl"]
    assert second.endswith(".jpg") and second != url and not first.exists()
    # Signing in again returns it too.
    assert login(client, role, identifier, **extra).get_json()["user"]["avatarUrl"] == second

    res = client.delete("/api/auth/me/avatar", headers=h)
    assert res.status_code == 200 and "avatarUrl" not in res.get_json()
    assert client.get("/api" + second).status_code == 404


def test_bad_profile_pictures_are_refused(client, customer_headers):
    h = customer_headers
    for image in (None, "", "https://evil.example/x.png", data_url(b"<svg/>", "image/svg+xml"),
                  "data:image/png;base64,not-base64!!", data_url(PNG + b"\x00" * (301 * 1024))):
        assert client.put("/api/auth/me/avatar", json={"image": image}, headers=h).status_code == 400
    assert client.put("/api/auth/me/avatar", json={"image": data_url(PNG)}).status_code == 401
    assert client.get("/api/media/avatars/..%2Fverification%2Fx.pdf").status_code == 404
    assert client.get("/api/media/avatars/" + "0" * 32 + ".png").status_code == 404
