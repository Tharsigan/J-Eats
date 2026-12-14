"""Call an existing J-Eats API route from inside Joe, as the signed-in user.

Joe's data tools and confirmed actions don't re-implement J-Eats rules: they
call the same routes the user's own screens call, in-process, with the user's
own bearer token from the current request. So the route's @require_role,
ownership filters, validation and business rules all apply exactly as they do
for the app, and Joe can never see or do more than the user could.

Only paths on ALLOWED (method, pattern) can be called. Nothing the model writes
becomes a path except ids that are checked against ID first.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from flask import current_app, request

ID = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")

# (method, path pattern). {id} is one checked id segment.
ALLOWED = {
    ("GET", "/api/admin/settings"),
    ("GET", "/api/slots"),
    ("GET", "/api/me/addresses"),
    ("GET", "/api/locations"),
    ("GET", "/api/complaints/mine"),
    ("GET", "/api/courier/jobs"),
    ("GET", "/api/courier/deliveries"),
    ("GET", "/api/courier/stats"),
    ("GET", "/api/cafeteria/orders"),
    ("GET", "/api/cafeteria/menu"),
    ("GET", "/api/cafeteria/analytics"),
    ("GET", "/api/admin/analytics"),
    ("GET", "/api/admin/stats"),
    ("POST", "/api/orders"),
    ("POST", "/api/orders/{id}/complaints"),
    ("POST", "/api/courier/jobs/{id}/accept"),
    ("POST", "/api/courier/jobs/{id}/decline"),
    ("POST", "/api/courier/jobs/{id}/release"),
    ("POST", "/api/courier/jobs/{id}/pickup"),
    ("POST", "/api/cafeteria/orders/{id}/status"),
}


class BridgeError(Exception):
    pass


@dataclass
class Response:
    status: int
    data: object

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def error(self) -> str:
        if isinstance(self.data, dict) and isinstance(self.data.get("error"), str):
            return self.data["error"]
        return "J-Eats could not do that right now."


def _pattern(path: str) -> str:
    parts = path.split("?")[0].split("/")
    out = []
    for i, p in enumerate(parts):
        # /api/orders/JE-1/complaints -> /api/orders/{id}/complaints (ids sit after a collection name)
        if i >= 3 and ID.match(p) and (parts[i - 1] in ("orders", "jobs")) and p not in ("mine", "active", "live"):
            out.append("{id}")
        else:
            out.append(p)
    return "/".join(out)


def call(method: str, path: str, *, json: dict | None = None, query: dict | None = None) -> Response:
    """Run one allowed route as the current request's user. Never raises for the route's own refusals."""
    method = method.upper()
    if (method, _pattern(path)) not in ALLOWED:
        raise BridgeError(f"{method} {path} is not a route Joe may call.")
    auth = request.headers.get("Authorization", "")
    if not auth:
        raise BridgeError("No signed-in user.")
    client = current_app.test_client()
    res = client.open(path, method=method, json=json, query_string=query or None,
                      headers={"Authorization": auth},
                      environ_base={"REMOTE_ADDR": request.remote_addr or "127.0.0.1"})
    try:
        data = res.get_json(silent=True)
    finally:
        res.close()
    return Response(res.status_code, data)
