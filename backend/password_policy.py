"""The rule for NEW passwords (registration, change, reset): Campus Shield C7.

    problem = password_policy.problem(password, email=..., name=...)   # None when acceptable

* 8 to 128 characters (OWASP ASVS 5.0: at least 8; long passphrases welcome).
* Not one of the commonly used passwords below, and not built from the account's
  email or name. Compared case-insensitively, ignoring spaces.
* No composition rules (no "must contain a symbol"): ASVS advises against them.

Existing passwords keep working at sign-in: the rule applies only when a password is set.
lib/validation/registration.ts mirrors the length so the forms agree with the API.
"""
from __future__ import annotations

MIN_LENGTH = 8
MAX_LENGTH = 128

# Commonly used passwords of 8+ characters (shorter ones already fail the length rule),
# plus obvious local ones (J Eats, the university, Sri Lanka).
COMMON = frozenset("""
password password1 password12 password123 passw0rd p@ssw0rd p@ssword pa55word password!
12345678 123456789 1234567890 0123456789 87654321 987654321 11111111 00000000 22222222
88888888 99999999 12341234 11223344 12121212 123123123 1234qwer qwer1234 1q2w3e4r 1q2w3e4r5t
1qaz2wsx zaq12wsx qwertyui qwertyuiop qwerty12 qwerty123 asdfghjk asdfghjkl zxcvbnm1 zxcvbnm123
q1w2e3r4 abc12345 abcd1234 abcdefgh a1b2c3d4 iloveyou iloveyou1 sunshine princess football
baseball welcome1 welcome123 letmein1 letmein123 trustno1 superman starwars whatever dragon12
monkey12 computer internet changeme changeme1 default1 admin123 admin1234 administrator
test1234 testtest demo1234 demodemo secret123 jeats123 jeats1234 jeatsjeats japura123
japura1234 sripali1 colombo1 colombo123 srilanka srilanka1 srilanka123 lanka123 university
student1 student123 sjp12345 usjp1234 jayewardenepura michael1 jennifer charlie1 shadow12
master12 killer12 freedom1 matrix12 1234abcd qazwsxedc passpass
""".split())


def _squash(text: str) -> str:
    return "".join((text or "").lower().split())


def problem(password: str, *, email: str | None = None, name: str | None = None) -> str | None:
    """Why `password` can't be used as a new password, or None when it can."""
    if not (MIN_LENGTH <= len(password) <= MAX_LENGTH):
        return f"Passwords need {MIN_LENGTH} to {MAX_LENGTH} characters."
    flat = _squash(password)
    if flat in COMMON or len(set(flat)) < 3:
        return "That password is too common or easy to guess. Try a short phrase only you would know."
    local = _squash((email or "").split("@")[0])
    if len(local) >= 4 and (flat == local or flat.startswith(local) and len(flat) - len(local) <= 4):
        return "Don't build your password from your email address."
    full_name = _squash(name or "")
    if len(full_name) >= 4 and flat.startswith(full_name) and len(flat) - len(full_name) <= 4:
        return "Don't build your password from your name."
    return None
