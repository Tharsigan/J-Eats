"""Phone notifications (Web Push) for in-app notifications.

Every notification `common.notify` writes for one user is also pushed to that
user's phones and browsers that turned alerts on (push_subscriptions), so an
order update or a chat message reaches the lock screen with the app closed.
Role-wide broadcasts are pushed only for PUSH_BROADCAST_TYPES (a new delivery
job for riders); other broadcasts (queue updates) stay in-app.

* The in-app switch per category (notifier.py) also governs push: a category
  switched off in the app is not pushed. Nothing is ever pushed by email here.
* Off until VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY are set and migration 026
  has run; with push off everything else works as before.
* Sending happens after the transaction commits, on a short-lived background
  thread, so a slow push service never holds up a request. A subscription the
  push service reports as gone (404/410) is deleted; one that fails 5 times in
  a row is deleted too.
* The payload carries the title, body, link and type only: never an order's
  handover code or a chat message's text (notifications don't hold those).

`python push.py --keys` prints a new VAPID key pair for .env.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading

from flask import current_app

log = logging.getLogger("jeats.push")

PUSH_BROADCAST_TYPES = frozenset({"job_new"})
MAX_FAILURES = 5
TTL_SECONDS = 60 * 60  # an order update older than an hour isn't worth showing
URGENT_TYPES = frozenset({"chat_message", "chat_message_rider", "rider_arrived", "order_on_the_way", "rider_assigned",
                          "order_update", "order_delivered", "order_cancelled", "order_declined", "job_new",
                          "job_cancelled", "job_updated", "delivery_problem"})


def configured(app=None) -> bool:
    cfg = (app or current_app).config
    return bool(cfg.get("VAPID_PUBLIC_KEY") and cfg.get("VAPID_PRIVATE_KEY"))


def table_ready() -> bool:
    from common import has_column

    return has_column("push_subscriptions", "endpoint_hash")


def enabled() -> bool:
    return configured() and table_ready()


def endpoint_hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- subscriptions
class PushError(Exception):
    pass


def save_subscription(tx, user_id: str, sub: dict, device: str | None) -> str:
    """Store (or move to this user) a browser's subscription. Returns its id."""
    from common import new_id, utcnow

    if not isinstance(sub, dict):
        raise PushError("Send the browser's push subscription.")
    endpoint = str(sub.get("endpoint") or "").strip()
    keys = sub.get("keys") if isinstance(sub.get("keys"), dict) else {}
    p256dh, auth = str(keys.get("p256dh") or "").strip(), str(keys.get("auth") or "").strip()
    if not endpoint.startswith("https://") or len(endpoint) > 700:
        raise PushError("That push subscription's endpoint isn't valid.")
    if not (20 <= len(p256dh) <= 200 and 8 <= len(auth) <= 100):
        raise PushError("That push subscription's keys aren't valid.")
    h = endpoint_hash(endpoint)
    existing = tx.query_one("SELECT id FROM push_subscriptions WHERE endpoint_hash = %s", (h,))
    now = utcnow()
    if existing:
        # Same browser, maybe a different account now (shared phone): it belongs to whoever subscribed last.
        tx.execute("""UPDATE push_subscriptions SET user_id = %s, endpoint = %s, p256dh = %s, auth = %s, device = %s,
                      failures = 0, last_used_at = %s WHERE id = %s""",
                   (user_id, endpoint, p256dh, auth, device, now, existing["id"]))
        return existing["id"]
    sid = new_id("push")
    tx.execute("""INSERT INTO push_subscriptions (id, user_id, endpoint, endpoint_hash, p256dh, auth, device, created_at)
                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", (sid, user_id, endpoint, h, p256dh, auth, device, now))
    return sid


def delete_subscription(tx, user_id: str, endpoint: str | None) -> None:
    """Remove this browser's subscription (or, with no endpoint, all of the user's)."""
    if endpoint:
        tx.execute("DELETE FROM push_subscriptions WHERE user_id = %s AND endpoint_hash = %s",
                   (user_id, endpoint_hash(endpoint)))
    else:
        tx.execute("DELETE FROM push_subscriptions WHERE user_id = %s", (user_id,))


# ---------------------------------------------------------------- sending
def queue(tx, *, user_id: str | None, role: str | None, type_: str | None, category: str,
          title: str, body: str, href: str | None) -> None:
    """Called by common.notify: push this notification once the transaction commits."""
    if role and type_ not in PUSH_BROADCAST_TYPES:
        return
    try:
        if not enabled():
            return
    except Exception:  # noqa: BLE001 - no app context or no database: never block a notification
        return
    app = current_app._get_current_object()
    payload = {"title": title[:160], "body": (body or "")[:300], "href": href or "/", "type": type_ or "general",
               "tag": f"{type_ or 'general'}:{href or ''}"}
    tx.after_commit(lambda: _dispatch(app, user_id, role, category, payload))


def _dispatch(app, user_id, role, category, payload) -> None:
    if app.config.get("PUSH_SYNC"):
        _deliver(app, user_id, role, category, payload)
        return
    threading.Thread(target=_deliver, args=(app, user_id, role, category, payload),
                     name="jeats-push", daemon=True).start()


def _targets(q, user_id, role, category) -> list[dict]:
    off = """NOT EXISTS (SELECT 1 FROM notification_preferences p WHERE p.user_id = s.user_id
             AND p.category = %s AND p.channel = 'in_app' AND p.enabled = FALSE)"""
    if user_id:
        return q(f"SELECT s.* FROM push_subscriptions s WHERE s.user_id = %s AND {off}", (user_id, category))
    return q(f"""SELECT s.* FROM push_subscriptions s JOIN users u ON u.id = s.user_id
                 WHERE u.role = %s AND {off}""", (role, category))


def _deliver(app, user_id, role, category, payload) -> None:
    from db import close_db, query, transaction
    from common import utcnow

    with app.app_context():
        try:
            subs = _targets(query, user_id, role, category)
            gone, failed, ok = [], [], []
            for s in subs:
                result = send_one(app, s, payload)
                (ok if result == "ok" else gone if result == "gone" else failed).append(s["id"])
            if gone or failed or ok:
                with transaction() as tx:
                    for sid in gone:
                        tx.execute("DELETE FROM push_subscriptions WHERE id = %s", (sid,))
                    for sid in failed:
                        tx.execute("UPDATE push_subscriptions SET failures = failures + 1 WHERE id = %s", (sid,))
                    if failed:
                        tx.execute("DELETE FROM push_subscriptions WHERE failures >= %s", (MAX_FAILURES,))
                    for sid in ok:
                        tx.execute("UPDATE push_subscriptions SET failures = 0, last_used_at = %s WHERE id = %s",
                                   (utcnow(), sid))
        except Exception:  # noqa: BLE001 - a push problem must never surface anywhere else
            log.exception("Push: could not deliver a notification")
        finally:
            close_db()


def send_one(app, sub: dict, payload: dict) -> str:
    """Send one push. Returns 'ok', 'gone' (delete the subscription) or 'failed'. Tests replace this."""
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        log.warning("Push: pywebpush is not installed; run pip install -r requirements.txt")
        return "failed"
    try:
        webpush(
            subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
            data=json.dumps(payload),
            vapid_private_key=app.config["VAPID_PRIVATE_KEY"],
            vapid_claims={"sub": app.config["VAPID_SUBJECT"]},
            ttl=TTL_SECONDS,
            headers={"Urgency": "high" if payload.get("type") in URGENT_TYPES else "normal"},
            timeout=10,
        )
        return "ok"
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (404, 410):
            return "gone"
        log.warning("Push: send failed (%s)", status or exc)
        return "failed"
    except Exception as exc:  # noqa: BLE001 - network errors and the like
        log.warning("Push: send failed (%s)", exc)
        return "failed"


# ---------------------------------------------------------------- CLI
def generate_keys() -> tuple[str, str]:
    """A new VAPID key pair as (public, private), both base64url, the form browsers and pywebpush take."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    raw_private = key.private_numbers().private_value.to_bytes(32, "big")
    raw_public = key.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return b64(raw_public), b64(raw_private)


if __name__ == "__main__":
    import sys

    if "--keys" in sys.argv:
        public, private = generate_keys()
        print(f"VAPID_PUBLIC_KEY={public}\nVAPID_PRIVATE_KEY={private}\nVAPID_SUBJECT=mailto:you@example.com")
    else:
        print(__doc__)
