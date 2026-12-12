"""Phone numbers in E.164 (+94771234567).

Decision D-5 (recommended answer, used until decided otherwise): Sri Lankan
mobile numbers only. Accepts 0771234567, 771234567, 94771234567,
+94 77 123 4567, (077) 123-4567 ... and returns +94771234567, or None.
"""
from __future__ import annotations

import re

_SL_MOBILE = re.compile(r"^\+947[0-8]\d{7}$")


def normalize(raw) -> str | None:
    """E.164 for a Sri Lankan mobile number, or None when it isn't one."""
    if raw is None:
        return None
    s = re.sub(r"[\s\-().]", "", str(raw).strip())
    if not s:
        return None
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("+"):
        candidate = s
    elif s.startswith("94") and len(s) == 11:
        candidate = "+" + s
    elif s.startswith("0") and len(s) == 10:
        candidate = "+94" + s[1:]
    elif s.startswith("7") and len(s) == 9:
        candidate = "+94" + s
    else:
        return None
    return candidate if _SL_MOBILE.match(candidate) else None


def is_valid(raw) -> bool:
    return normalize(raw) is not None


def masked(e164: str | None) -> str:
    """For logs: +9477•••••67."""
    if not e164:
        return "-"
    return e164[:5] + "•" * max(0, len(e164) - 7) + e164[-2:]
