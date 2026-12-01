"""Step 3: the model reads a supplier's pages into a card; code keeps only facts found on the pages."""
from __future__ import annotations

from urllib.parse import urlsplit

from . import llm, prompts, schemas, verify
from .discover import Candidate, identity
from .fetch import Page

FACTS = ("min_order", "price", "certificates", "delivery")


def _t(s: str) -> str:
    return s.strip().replace("\u2014", "-").replace("\u2013", "-")


def _pages_block(pages: list[Page]) -> str:
    return "\n\n".join(f"[PAGE {i}] {p.url}\n{p.text}" for i, p in enumerate(pages, 1))


def unreachable(c: Candidate, pages: list[Page]) -> dict:
    """Card for a supplier whose site could not be read: only what search said, clearly marked."""
    return {
        "id": identity(c.url), "name": c.name, "url": c.url, "site": _root(c.url),
        "site_ok": False, "site_error": pages[0].error or "сайт не открылся",
        "supplier_type": "other", "products": "", "summary": c.reason, "found_reason": c.reason,
        "category_fit": "unknown", "category_quote": "", "city": "", "regions": "",
        "region_fit": "unknown", "region_quote": "", "phones": [], "emails": [],
        "facts": {k: None for k in FACTS}, "dropped": 0, "pages": [],
    }


def _root(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/"


def read(c: Candidate, pages: list[Page], category: str, region: str) -> dict | None:
    """Return a verified card, or None when the pages are not about one supplier of this product."""
    user = prompts.EXTRACT_USER.format(category=category, region=region, pages=_pages_block(pages))
    data = llm.json_call(prompts.EXTRACT_SYSTEM, user, schemas.SUPPLIER, effort="low", tag=f"extract {c.name}")
    if not data["is_supplier_page"] or data["category_fit"] == "none":
        return None
    dropped = 0

    def checked(items: list[dict], finder) -> list[dict]:
        nonlocal dropped
        out, keys = [], set()
        for it in items:
            page = finder(it["value"], pages)
            key = verify.phone_key(it["value"]) or it["value"].strip().lower()
            if page is None:
                dropped += 1
            elif key not in keys:
                keys.add(key)
                out.append({"value": it["value"].strip(), "url": page.url})
        return out

    facts = {}
    for k in FACTS:
        f = data[k]
        if not _t(f["value"]):
            facts[k] = None
            continue
        page = verify.quote_on(f["quote"], pages)
        if page is None:
            dropped += 1
            facts[k] = None
        else:
            facts[k] = {"value": _t(f["value"]), "quote": f["quote"].strip(), "url": page.url}

    region_fit, region_quote = data["region_fit"], data["region_quote"].strip()
    if region_fit != "unknown" and verify.quote_on(region_quote, pages) is None:
        region_fit, region_quote = "unknown", ""
    category_quote = data["category_quote"].strip()
    if verify.quote_on(category_quote, pages) is None:
        category_quote = ""

    return {
        "id": identity(c.url), "name": _t(data["name"]) or c.name, "url": pages[0].url if pages[0].ok else c.url,
        "site": _root(c.url), "site_ok": True, "site_error": "",
        "supplier_type": data["supplier_type"], "products": _t(data["products"]),
        "summary": _t(data["summary"]), "found_reason": c.reason,
        "category_fit": data["category_fit"], "category_quote": category_quote,
        "city": _t(data["city"]), "regions": _t(data["regions"]),
        "region_fit": region_fit, "region_quote": region_quote,
        "phones": checked(data["phones"], verify.phone_on),
        "emails": checked(data["emails"], verify.email_on),
        "facts": facts, "dropped": dropped, "pages": [p.url for p in pages],
    }
