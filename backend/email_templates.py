"""The emails J Eats sends: (subject, plain text, HTML) for each kind."""
from html import escape

BRAND = "J Eats"
# The logo travels inside each email as an inline image (see mailer.LOGO_CID),
# so it shows even though the site may run on localhost.
LOGO_CID = "jeats-logo"


def _html(title: str, paragraphs: list[str], button: tuple[str, str] | None = None, footer: str = "") -> str:
    parts = [f"<p style=\"margin:0 0 14px\">{p}</p>" for p in paragraphs]
    if button:
        label, url = button
        parts.append(
            f'<p style="margin:22px 0"><a href="{escape(url, quote=True)}" '
            'style="background:#e4572e;color:#fff;padding:12px 20px;border-radius:10px;'
            f'text-decoration:none;font-weight:600">{escape(label)}</a></p>'
            f'<p style="margin:0 0 14px;font-size:13px;color:#666">Or paste this link into your browser:<br>'
            f'<span style="word-break:break-all">{escape(url)}</span></p>'
        )
    if footer:
        parts.append(f'<p style="margin:22px 0 0;font-size:13px;color:#666">{footer}</p>')
    return (
        '<!doctype html><html><body style="margin:0;background:#f6f4f1;font-family:Arial,Helvetica,sans-serif;color:#222">'
        '<div style="max-width:520px;margin:0 auto;padding:28px 20px">'
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin-bottom:18px"><tr>'
        f'<td style="vertical-align:middle"><img src="cid:{LOGO_CID}" width="56" height="56" alt="{BRAND}" '
        'style="display:block;width:56px;height:56px;border:0"></td>'
        f'<td style="vertical-align:middle;padding-left:12px;font-size:20px;font-weight:700">{BRAND}</td>'
        '</tr></table>'
        '<div style="background:#fff;border-radius:14px;padding:24px">'
        f'<h1 style="font-size:20px;margin:0 0 14px">{escape(title)}</h1>'
        + "".join(parts)
        + "</div></div></body></html>"
    )


def verify_email(name: str, url: str, hours: int) -> tuple[str, str, str]:
    subject = "Confirm your email for J Eats"
    text = (
        f"Hi {name},\n\n"
        "Thanks for registering with J Eats. Please confirm that this is your email address:\n\n"
        f"{url}\n\n"
        f"The link works once and expires in {hours} hours. After you confirm, an administrator "
        "will review your documents and you can sign in once they approve your account.\n\n"
        "If you didn't register, you can ignore this email.\n\n- J Eats"
    )
    html = _html(
        "Confirm your email address",
        [
            f"Hi {escape(name)},",
            "Thanks for registering with J Eats. Please confirm that this is your email address.",
            "After you confirm, an administrator will review your documents. You can sign in once they approve your account.",
        ],
        ("Confirm my email", url),
        f"The link works once and expires in {hours} hours. If you didn't register, you can ignore this email.",
    )
    return subject, text, html


def password_reset(name: str, url: str, minutes: int) -> tuple[str, str, str]:
    subject = "Reset your J Eats password"
    text = (
        f"Hi {name},\n\n"
        "Someone (hopefully you) asked to reset the password for your J Eats account. "
        "Choose a new password here:\n\n"
        f"{url}\n\n"
        f"The link works once and expires in {minutes} minutes. If you didn't ask for this, "
        "ignore this email: your password stays the same.\n\n- J Eats"
    )
    html = _html(
        "Reset your password",
        [
            f"Hi {escape(name)},",
            "Someone (hopefully you) asked to reset the password for your J Eats account.",
        ],
        ("Choose a new password", url),
        f"The link works once and expires in {minutes} minutes. If you didn't ask for this, ignore this email: "
        "your password stays the same.",
    )
    return subject, text, html


def password_changed(name: str, reset_url: str) -> tuple[str, str, str]:
    subject = "Your J Eats password was changed"
    text = (
        f"Hi {name},\n\n"
        "The password for your J Eats account was just changed, and you were signed out on your other devices.\n\n"
        f"If this wasn't you, reset your password straight away: {reset_url}\n\n- J Eats"
    )
    html = _html(
        "Your password was changed",
        [
            f"Hi {escape(name)},",
            "The password for your J Eats account was just changed, and you were signed out on your other devices.",
            f'If this wasn\'t you, <a href="{escape(reset_url, quote=True)}">reset your password</a> straight away.',
        ],
    )
    return subject, text, html


def new_sign_in(name: str, device: str, network: str | None, security_url: str, reset_url: str) -> tuple[str, str, str]:
    """Campus Shield: a sign-in from a browser and network not seen on this account for 90 days."""
    where = f" from network {network}" if network else ""
    subject = "New sign-in to your J Eats account"
    text = (
        f"Hi {name},\n\n"
        f"Your J Eats account was just signed in on {device}{where}.\n\n"
        f"If this was you, there's nothing to do. If not, sign that device out under Profile > Security "
        f"({security_url}) and reset your password: {reset_url}\n\n- J Eats"
    )
    html = _html(
        "New sign-in to your account",
        [
            f"Hi {escape(name)},",
            f"Your J Eats account was just signed in on <strong>{escape(device)}</strong>{escape(where)}.",
            "If this was you, there's nothing to do.",
            f'If not, <a href="{escape(security_url, quote=True)}">sign that device out</a> and '
            f'<a href="{escape(reset_url, quote=True)}">reset your password</a>.',
        ],
    )
    return subject, text, html


def security_change(name: str, what: str, security_url: str, reset_url: str) -> tuple[str, str, str]:
    """Campus Shield: two-step verification turned on, off or changed, or a recovery code used."""
    subject = f"J Eats security: {what}"
    text = (
        f"Hi {name},\n\n{what} on your J Eats account.\n\n"
        f"If this wasn't you, reset your password now ({reset_url}) and check Profile > Security ({security_url}).\n\n- J Eats"
    )
    html = _html(
        what,
        [
            f"Hi {escape(name)},",
            f"{escape(what)} on your J Eats account.",
            f'If this wasn\'t you, <a href="{escape(reset_url, quote=True)}">reset your password</a> now and check '
            f'<a href="{escape(security_url, quote=True)}">Profile &gt; Security</a>.',
        ],
    )
    return subject, text, html


def mfa_code(name: str, code: str, minutes: int) -> tuple[str, str, str]:
    """Campus Shield: the emailed second-step code. Sent as sensitive mail (body wiped after sending)."""
    subject = f"{code} is your J Eats verification code"
    text = (
        f"Hi {name},\n\nYour J Eats verification code is {code}. It expires in {minutes} minutes.\n\n"
        "J Eats staff will never ask you for this code. If you didn't just sign in, someone has your "
        "password: reset it now.\n\n- J Eats"
    )
    html = _html(
        "Your verification code",
        [
            f"Hi {escape(name)},",
            f'Your J Eats verification code is <strong style="font-size:22px;letter-spacing:4px">{escape(code)}</strong>. '
            f"It expires in {minutes} minutes.",
            "J Eats staff will never ask you for this code. If you didn't just sign in, someone has your password: reset it now.",
        ],
    )
    return subject, text, html


# ------------------------------------------------------------ event emails (Phase 5)
# Each can be turned off by the user under notification preferences, except
# the account decision, which is sent once and before the user can sign in.
PREFS_FOOTER = "You can choose which emails J Eats sends you under Notifications on your profile."


def _rs(amount) -> str:
    f = float(amount)
    return f"Rs. {f:,.0f}" if f.is_integer() else f"Rs. {f:,.2f}"


ROLE_LABEL = {"customer": "customer", "courier": "rider", "cafeteria": "cafeteria", "admin": "admin"}


def account_approved(name: str, role: str, login_url: str) -> tuple[str, str, str]:
    label = ROLE_LABEL.get(role, role)
    subject = "Your J Eats account is approved"
    text = (
        f"Hi {name},\n\n"
        f"Good news: an administrator checked your documents and approved your J Eats {label} account. "
        f"You can sign in now:\n\n{login_url}\n\n- J Eats"
    )
    html = _html(
        "Your account is approved",
        [f"Hi {escape(name)},",
         f"Good news: an administrator checked your documents and approved your J Eats {escape(label)} account."],
        ("Sign in", login_url),
    )
    return subject, text, html


def account_rejected(name: str, register_url: str) -> tuple[str, str, str]:
    subject = "Your J Eats application was not approved"
    text = (
        f"Hi {name},\n\n"
        "An administrator could not verify the documents you sent with your J Eats application, "
        "so your account was not approved.\n\n"
        f"If you think this is a mistake, you can apply again with clearer documents: {register_url}\n\n- J Eats"
    )
    html = _html(
        "Your application was not approved",
        [f"Hi {escape(name)},",
         "An administrator could not verify the documents you sent with your J Eats application, "
         "so your account was not approved.",
         "If you think this is a mistake, you can apply again with clearer documents."],
        ("Apply again", register_url),
    )
    return subject, text, html


def receipt(name: str, order: dict, lines: list[dict], vendor: str, track_url: str) -> tuple[str, str, str]:
    oid = order["id"]
    method = {"wallet": "J Eats wallet", "card": "card", "cash": "cash"}.get(order["payment_method"], order["payment_method"])
    rows = [(f"{l['qty']} × {l['name']}", _rs(float(l["unit_price"]) * l["qty"])) for l in lines]
    if float(order.get("delivery_fee") or 0):
        rows.append(("Delivery fee", _rs(order["delivery_fee"])))
    if float(order.get("discount") or 0):
        rows.append((f"Promo {order.get('promo_code') or ''}".strip(), "-" + _rs(order["discount"])))
    subject = f"Your J Eats receipt for {oid}"
    text = (
        f"Hi {name},\n\nThanks for your order from {vendor}.\n\n"
        f"Order    {oid}\nReceipt  RC-{oid[3:]}\nPaid by  {method}"
        f"{' · ' + order['payment_ref'] if order.get('payment_ref') else ''}\n\n"
        + "\n".join(f"  {a:<36} {b}" for a, b in rows)
        + f"\n  {'TOTAL':<36} {_rs(order['total'])}\n\n"
        f"Track your order: {track_url}\n\n{PREFS_FOOTER}\n\n- J Eats"
    )
    table = "".join(
        f'<tr><td style="padding:4px 0">{escape(a)}</td><td style="padding:4px 0;text-align:right">{escape(b)}</td></tr>'
        for a, b in rows
    )
    table = (
        '<table style="width:100%;border-collapse:collapse;font-size:14px">' + table
        + '<tr><td style="padding:8px 0;border-top:1px solid #eee;font-weight:700">Total</td>'
        f'<td style="padding:8px 0;border-top:1px solid #eee;text-align:right;font-weight:700">{escape(_rs(order["total"]))}</td></tr>'
        "</table>"
    )
    html = _html(
        f"Receipt for {oid}",
        [f"Hi {escape(name)},",
         f"Thanks for your order from {escape(vendor)}. Receipt RC-{escape(oid[3:])}, paid by {escape(method)}.",
         table],
        ("Track my order", track_url),
        PREFS_FOOTER,
    )
    return subject, text, html


def refund(name: str, order_id: str, amount, method: str, url: str) -> tuple[str, str, str]:
    where = {"wallet": "back in your J Eats wallet", "card": "on its way back to your card"}.get(
        method, "refunded")
    subject = f"Refund of {_rs(amount)} for {order_id}"
    text = (
        f"Hi {name},\n\nOrder {order_id} was cancelled, so {_rs(amount)} is {where}."
        f"{' Card refunds can take a few working days to show.' if method == 'card' else ''}\n\n"
        f"{url}\n\n{PREFS_FOOTER}\n\n- J Eats"
    )
    html = _html(
        "Your refund",
        [f"Hi {escape(name)},",
         f"Order {escape(order_id)} was cancelled, so <strong>{escape(_rs(amount))}</strong> is {escape(where)}."
         + (" Card refunds can take a few working days to show." if method == "card" else "")],
        ("View details", url),
        PREFS_FOOTER,
    )
    return subject, text, html


def payout_approved(name: str, amount, reference: str | None, url: str) -> tuple[str, str, str]:
    ref = f" (reference {reference})" if reference else ""
    subject = f"Payout of {_rs(amount)} approved"
    text = (
        f"Hi {name},\n\nYour payout request for {_rs(amount)} was approved and sent to your bank account{ref}.\n\n"
        f"{url}\n\n{PREFS_FOOTER}\n\n- J Eats"
    )
    html = _html(
        "Your payout is on its way",
        [f"Hi {escape(name)},",
         f"Your payout request for <strong>{escape(_rs(amount))}</strong> was approved and sent to your bank account"
         f"{escape(ref)}."],
        ("View earnings", url),
        PREFS_FOOTER,
    )
    return subject, text, html


def payout_rejected(name: str, amount, reason: str, url: str) -> tuple[str, str, str]:
    subject = f"Payout of {_rs(amount)} not approved"
    text = (
        f"Hi {name},\n\nYour payout request for {_rs(amount)} was not approved: {reason}\n"
        f"The money is still in your J Eats wallet.\n\n{url}\n\n{PREFS_FOOTER}\n\n- J Eats"
    )
    html = _html(
        "Your payout was not approved",
        [f"Hi {escape(name)},",
         f"Your payout request for <strong>{escape(_rs(amount))}</strong> was not approved: {escape(reason)}",
         "The money is still in your J Eats wallet."],
        ("View earnings", url),
        PREFS_FOOTER,
    )
    return subject, text, html


def settlement_paid(name: str, vendor: str, amount, reference: str | None, method: str, url: str) -> tuple[str, str, str]:
    how = "by bank transfer" if method == "bank" else "in cash"
    ref = f" Reference: {reference}." if reference else ""
    subject = f"J Eats paid {vendor} {_rs(amount)}"
    text = (
        f"Hi {name},\n\nJ Eats has paid {vendor} {_rs(amount)} {how} for your sales.{ref}\n\n"
        f"{url}\n\n{PREFS_FOOTER}\n\n- J Eats"
    )
    html = _html(
        "Payment sent",
        [f"Hi {escape(name)},",
         f"J Eats has paid {escape(vendor)} <strong>{escape(_rs(amount))}</strong> {how} for your sales.{escape(ref)}"],
        ("Open dashboard", url),
        PREFS_FOOTER,
    )
    return subject, text, html


# ---------------------------------------------------------------- campus events
EVENT_TYPE_LABEL = {"stall": "Stall", "movie": "Movie screening"}


def _event_rows(ev: dict) -> list[tuple[str, str]]:
    """ev: reference, type, title, date, time, location (already formatted strings)."""
    return [
        ("Registration ID", ev["reference"]),
        ("Event", ev["title"]),
        ("Type", EVENT_TYPE_LABEL.get(ev["type"], ev["type"])),
        ("Date", ev["date"]),
        ("Time", ev["time"]),
        ("Location", ev["location"]),
    ]


def _event_table(rows: list[tuple[str, str]]) -> str:
    body = "".join(
        f'<tr><td style="padding:4px 12px 4px 0;color:#666;white-space:nowrap">{escape(a)}</td>'
        f'<td style="padding:4px 0;font-weight:600">{escape(b)}</td></tr>'
        for a, b in rows
    )
    return f'<table style="border-collapse:collapse;font-size:14px">{body}</table>'


def _event_text(rows: list[tuple[str, str]]) -> str:
    return "\n".join(f"  {a + ':':<17} {b}" for a, b in rows)


def event_received(name: str, ev: dict, url: str) -> tuple[str, str, str]:
    rows = _event_rows(ev) + [("Status", "Pending approval")]
    subject = "J-Eats – Event Registration Received"
    text = (
        f"Hi {name},\n\nWe received your campus event registration. An administrator will review it "
        "and you will get another email once it is approved or rejected.\n\n"
        f"{_event_text(rows)}\n\nSee your registrations: {url}\n\n- J Eats"
    )
    html = _html(
        "Event registration received",
        [f"Hi {escape(name)},",
         "We received your campus event registration. An administrator will review it and you will get "
         "another email once it is approved or rejected.",
         _event_table(rows)],
        ("View my registrations", url),
    )
    return subject, text, html


def event_approved(name: str, ev: dict, url: str) -> tuple[str, str, str]:
    rows = _event_rows(ev) + [("Status", "Approved")]
    subject = "J-Eats – Your Event Has Been Approved!"
    text = (
        f"Hi {name},\n\nGood news: your event has been approved and is now listed on Campus Events "
        f"for everyone on campus.\n\n{_event_text(rows)}\n\nSee it here: {url}\n\n- J Eats"
    )
    html = _html(
        "Your event has been approved!",
        [f"Hi {escape(name)},",
         "Good news: your event has been approved and is now listed on Campus Events for everyone on campus.",
         _event_table(rows)],
        ("View Campus Events", url),
    )
    return subject, text, html


def event_rejected(name: str, ev: dict, reason: str, url: str) -> tuple[str, str, str]:
    rows = _event_rows(ev) + [("Status", "Rejected")]
    subject = "J-Eats – Event Registration Update"
    text = (
        f"Hi {name},\n\nAn administrator reviewed your event registration and could not approve it.\n\n"
        f"Reason: {reason}\n\n{_event_text(rows)}\n\n"
        f"You can register again with the changes: {url}\n\n- J Eats"
    )
    html = _html(
        "Your event registration was not approved",
        [f"Hi {escape(name)},",
         "An administrator reviewed your event registration and could not approve it.",
         f"<strong>Reason:</strong> {escape(reason)}",
         _event_table(rows)],
        ("View my registrations", url),
    )
    return subject, text, html


def event_cancelled(name: str, ev: dict, reason: str | None, url: str) -> tuple[str, str, str]:
    rows = _event_rows(ev) + [("Status", "Cancelled")]
    subject = "J-Eats – Event Registration Update"
    why = f"\n\nReason: {reason}" if reason else ""
    text = (
        f"Hi {name},\n\nYour event has been cancelled and is no longer listed on Campus Events.{why}\n\n"
        f"{_event_text(rows)}\n\nSee your registrations: {url}\n\n- J Eats"
    )
    paragraphs = [f"Hi {escape(name)},", "Your event has been cancelled and is no longer listed on Campus Events."]
    if reason:
        paragraphs.append(f"<strong>Reason:</strong> {escape(reason)}")
    html = _html("Your event was cancelled", paragraphs + [_event_table(rows)], ("View my registrations", url))
    return subject, text, html


def event_admin_new(admin_name: str, student: str, ev: dict, url: str) -> tuple[str, str, str]:
    rows = _event_rows(ev) + [("Submitted by", student)]
    subject = f"J-Eats – New event registration to review ({ev['reference']})"
    text = (
        f"Hi {admin_name},\n\nA new campus event registration is waiting for approval.\n\n"
        f"{_event_text(rows)}\n\nReview it: {url}\n\n- J Eats"
    )
    html = _html(
        "New event registration to review",
        [f"Hi {escape(admin_name)},", "A new campus event registration is waiting for approval.", _event_table(rows)],
        ("Review registrations", url),
    )
    return subject, text, html
