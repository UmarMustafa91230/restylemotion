"""
emails.py – e-mail format check for the account endpoints. Same rules as frontend/lib/email.ts;
repeated here because a request can reach the API without going through the website.
Whether the mailbox exists is proven by the code sent to it during signup, not by this check.
"""
import re

INVALID_EMAIL = "Please enter a valid e-mail address, for example name@gmail.com."
_LOCAL = re.compile(r"[a-z0-9_%+'-]+(\.[a-z0-9_%+'-]+)*")
_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
_TLD = re.compile(r"[a-z]{2,63}|xn--[a-z0-9-]+")


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def is_valid_email(value: str) -> bool:
    email = normalize_email(value)
    if not email or len(email) > 254 or email.count("@") != 1:
        return False
    local, domain = email.split("@")
    labels = domain.split(".")
    return (len(local) <= 64 and bool(_LOCAL.fullmatch(local)) and len(labels) >= 2
            and all(_LABEL.fullmatch(x) for x in labels) and bool(_TLD.fullmatch(labels[-1])))
