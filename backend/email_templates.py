"""The emails J Eats sends: (subject, plain text, HTML) for each kind."""
from html import escape

BRAND = "J Eats"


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
        f'<div style="font-size:20px;font-weight:700;margin-bottom:18px">{BRAND}</div>'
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
