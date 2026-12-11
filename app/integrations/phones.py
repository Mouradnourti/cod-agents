"""Phone helpers for click-to-chat links. Pure functions, no I/O."""
import re

_ALLOWED = re.compile(r"^\+?[\d\s\-().]+$")


def normalize_phone(raw: str, default_country_code: str = "212") -> str | None:
    """Return international digits for wa.me (no '+'), or None if the number can't be used.

    +212612345678 / 00212612345678 -> 212612345678; 0612345678 -> <country code>612345678.
    The result must be 8-15 digits (E.164 maximum is 15).
    """
    s = (raw or "").strip()
    if not s or not _ALLOWED.match(s):
        return None
    digits = re.sub(r"\D", "", s)
    if s.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):  # single leading 0 = national format
        digits = re.sub(r"\D", "", default_country_code) + digits[1:]
    return digits if 8 <= len(digits) <= 15 else None


def mask_phone_display(phone: str) -> str:
    """'••••1234' for showing in the UI and logs; never the full number."""
    digits = re.sub(r"\D", "", phone or "")
    return "••••" + digits[-4:] if digits else "••••"


def phone_key(raw: str, default_country_code: str = "212") -> str:
    """Customer key: the normalised phone, else the digits only (last 20). '' when no digits at all."""
    norm = normalize_phone(raw, default_country_code)
    if norm is not None:
        return norm
    return re.sub(r"\D", "", raw or "")[-20:]
