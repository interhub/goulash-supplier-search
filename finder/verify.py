"""Code checks that every contact and quoted fact really is on the downloaded pages."""
from __future__ import annotations

import re
import unicodedata

from .fetch import Page

PHONE_RE = re.compile(r"\+?\d[\d \-().]{8,20}\d")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def phone_key(value: str) -> str:
    """Last ten digits identify a Russian number regardless of +7, 8 and formatting."""
    digits = re.sub(r"\D", "", value)
    return digits[-10:] if len(digits) >= 10 else ""


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower().replace("ё", "е")
    s = s.replace("«", '"').replace("»", '"').replace("“", '"').replace("”", '"')
    return re.sub(r"[^0-9a-zа-я%₽$€.,]+", " ", s).strip()


def page_phones(page: Page) -> set[str]:
    found = set()
    for m in PHONE_RE.findall(page.full):
        digits = re.sub(r"\D", "", m)
        if 10 <= len(digits) <= 11:
            found.add(digits[-10:])
    return found


def page_emails(page: Page) -> set[str]:
    return {e.lower().rstrip(".") for e in EMAIL_RE.findall(page.raw or page.full)}


def phone_on(value: str, pages: list[Page]) -> Page | None:
    key = phone_key(value)
    if not key:
        return None
    return next((p for p in pages if key in page_phones(p)), None)


def email_on(value: str, pages: list[Page]) -> Page | None:
    v = value.strip().lower()
    return next((p for p in pages if v in page_emails(p)), None)


def quote_on(quote: str, pages: list[Page]) -> Page | None:
    q = _norm(quote.replace("...", " ").replace("…", " "))
    if len(q) < 4:
        return None
    for p in pages:
        hay = _norm(p.full)
        if q in hay:
            return p
        words = q.split()
        if len(words) >= 6:
            windows = [" ".join(words[i:i + 4]) for i in range(0, len(words) - 3, 2)]
            if sum(w in hay for w in windows) / len(windows) >= 0.7:
                return p
    return None
