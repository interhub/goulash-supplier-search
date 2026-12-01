"""Step 1: web search finds candidate suppliers; only URLs seen in real search results are kept."""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import llm, prompts, schemas

# Shared platforms host many companies, so one company there is identified by the full path.
PLATFORMS = ("agroserver.ru", "pulscen.ru", "tiu.ru", "satom.ru", "flagma.ru", "regtorg.ru", "b2b-center.ru",
             "rusprofile.ru", "2gis.ru", "yandex.ru", "fis.ru", "foodmarkets.ru", "blizko.ru")
BLOCKED = ("ozon.ru", "wildberries.ru", "market.yandex.ru", "avito.ru", "megamarket.ru", "aliexpress.ru",
           "hh.ru", "youtube.com", "vk.com", "wikipedia.org", "dzen.ru")


@dataclass
class Candidate:
    name: str
    url: str
    reason: str


def clean_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")])
    scheme = parts.scheme if parts.scheme in ("http", "https") else "https"
    return urlunsplit((scheme, parts.netloc.lower(), parts.path or "/", query, ""))


def host(url: str) -> str:
    h = urlsplit(url).netloc.lower().split(":")[0]
    return h[4:] if h.startswith("www.") else h


def _matches(h: str, domains: tuple[str, ...]) -> bool:
    return any(h == d or h.endswith("." + d) for d in domains)


def identity(url: str) -> str:
    """Key used to tell suppliers apart: the site, or the company page on a shared platform."""
    h = host(url)
    return h + urlsplit(url).path.rstrip("/") if _matches(h, PLATFORMS) else h


def find(category: str, region: str, limit: int, on_progress=lambda m: None) -> list[Candidate]:
    user = prompts.DISCOVER_USER.format(category=category, region=region, limit=limit)
    answer, sources = llm.search_call(prompts.DISCOVER_SYSTEM, user, schemas.CANDIDATES,
                                      city=region, effort="low", tag="discover")
    seen_hosts = {host(u) for u in sources}
    out: list[Candidate] = []
    keys: set[str] = set()
    for c in answer["candidates"]:
        url = clean_url(c["url"])
        h = host(url)
        if not h or _matches(h, BLOCKED):
            on_progress(f"пропущен {c['name']}: маркетплейс или не сайт поставщика")
            continue
        if h not in seen_hosts:
            on_progress(f"пропущен {c['name']}: адреса {h} нет в результатах поиска")
            continue
        key = identity(url)
        if key in keys:
            continue
        keys.add(key)
        out.append(Candidate(name=c["name"].strip(), url=url, reason=c["reason"].strip().replace("\u2014", "-")))
    return out[:limit]
