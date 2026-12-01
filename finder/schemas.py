"""JSON schemas for structured model output (strict mode: every field required, no extras)."""
from __future__ import annotations


def _obj(props: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "properties": props, "required": list(props)}


_str = {"type": "string"}
_int = {"type": "integer"}

CANDIDATES = _obj({
    "candidates": {"type": "array", "items": _obj({
        "name": _str,
        "url": _str,
        "reason": _str,
    })},
})

_contact = _obj({"value": _str, "page": _int})
_fact = _obj({"value": _str, "quote": _str, "page": _int})

SUPPLIER = _obj({
    "is_supplier_page": {"type": "boolean"},
    "name": _str,
    "supplier_type": {"type": "string",
                      "enum": ["manufacturer", "distributor", "wholesaler", "retail", "directory", "other"]},
    "products": _str,
    "category_fit": {"type": "string", "enum": ["exact", "related", "none"]},
    "category_quote": _str,
    "city": _str,
    "regions": _str,
    "region_fit": {"type": "string", "enum": ["local", "delivers", "other_region", "unknown"]},
    "region_quote": _str,
    "phones": {"type": "array", "items": _contact},
    "emails": {"type": "array", "items": _contact},
    "min_order": _fact,
    "price": _fact,
    "certificates": _fact,
    "delivery": _fact,
    "summary": _str,
})
