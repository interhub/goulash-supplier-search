"""Step 2: download a supplier's page plus its contacts, delivery and wholesale pages, as plain text."""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .discover import host

USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.5",
           "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
TIMEOUT = httpx.Timeout(15.0, connect=8.0)
MAX_BYTES = 3_000_000
PAGE_CHARS = 7000
EXTRA_PAGES = 3

# Links worth following, in priority order: contacts first, then terms a buyer asks about.
LINK_HINTS = [
    ("contacts", re.compile(r"контакт|contact|kontakt|svyaz|связаться", re.I)),
    ("delivery", re.compile(r"доставк|dostavk|delivery|оплат|oplat", re.I)),
    ("wholesale", re.compile(r"опт|opt|horeca|хорека|партн|partner|сотруднич|dlya-biznesa|для бизнеса", re.I)),
    ("about", re.compile(r"о компании|о нас|about|o-kompanii|sertifik|сертифик|документ", re.I)),
]


@dataclass
class Page:
    url: str
    ok: bool
    text: str = ""  # what the model reads: head and footer of a long page
    full: str = ""  # the whole page text, used by the checks
    raw: str = ""
    error: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)


def _html_to_page(url: str, html: str) -> Page:
    tree = HTMLParser(html)
    links = []
    for a in tree.css("a[href]"):
        href = a.attributes.get("href") or ""
        links.append((urljoin(url, href), (a.text() or "").strip()))
    specials = [h for h, _ in links if h.startswith(("tel:", "mailto:"))]
    for node in tree.css("script, style, noscript, svg, template, iframe"):
        node.decompose()
    title = tree.css_first("title")
    body = tree.body.text(separator="\n") if tree.body else tree.text(separator="\n")
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in body.splitlines()]
    text = "\n".join(ln for ln in lines if ln)
    head = (title.text().strip() + "\n") if title else ""
    tail = ("\nLinks: " + " ".join(dict.fromkeys(specials))) if specials else ""
    full = head + text
    short = full if len(full) <= PAGE_CHARS else full[:PAGE_CHARS - 2000] + "\n[...]\n" + full[-2000:]
    return Page(url=url, ok=True, text=short + tail, full=full + tail, raw=html, links=links)


async def _get(client: httpx.AsyncClient, url: str) -> Page:
    try:
        resp = await client.get(url)
        if resp.status_code >= 400:
            return Page(url=url, ok=False, error=f"сайт ответил ошибкой {resp.status_code}")
        if "html" not in resp.headers.get("content-type", "html"):
            return Page(url=url, ok=False, error="это не веб-страница")
        page = _html_to_page(str(resp.url), resp.text[:MAX_BYTES])
        if len(page.full) < 200:
            page.ok, page.error = False, "страница почти пустая (сайт рисует её скриптом)"
        return page
    except httpx.TimeoutException:
        return Page(url=url, ok=False, error="сайт не ответил за 15 секунд")
    except httpx.HTTPError as exc:
        return Page(url=url, ok=False, error=f"сайт не открылся ({exc.__class__.__name__})")


def _pick_links(page: Page, done: set[str]) -> list[str]:
    site = host(page.url)
    picked: list[str] = []
    for _, pattern in LINK_HINTS:
        for href, label in page.links:
            if len(picked) >= EXTRA_PAGES:
                return picked
            if not href.startswith("http") or host(href) != site:
                continue
            clean = href.split("#")[0]
            if clean in done or clean in picked or re.search(r"\.(pdf|jpe?g|png|docx?|xlsx?|zip)$", clean, re.I):
                continue
            path = urlsplit(clean).path
            if pattern.search(label) or pattern.search(path):
                picked.append(clean)
                break
    return picked


async def _site(client: httpx.AsyncClient, url: str) -> list[Page]:
    first = await _get(client, url)
    pages = [first]
    root = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}/"
    base = first
    if url.rstrip("/") != root.rstrip("/"):
        home = await _get(client, root)
        if home.ok:
            pages.append(home)
            if not first.ok:
                base = home
    if base.ok:
        done = {p.url for p in pages}
        extra = await asyncio.gather(*(_get(client, u) for u in _pick_links(base, done)))
        pages.extend(p for p in extra if p.ok)
    return pages


async def _all(urls: list[str]) -> list[list[Page]]:
    # Some Russian sites use certificates from the national CA that public trust stores lack;
    # pages are only read, never submitted to, so certificate checks are skipped.
    limits = httpx.Limits(max_connections=12)
    async with httpx.AsyncClient(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True,
                                 limits=limits, verify=False) as client:
        return await asyncio.gather(*(_site(client, u) for u in urls))


def fetch_sites(urls: list[str]) -> list[list[Page]]:
    """For each URL return its pages; the first item is always the URL itself (maybe failed)."""
    return asyncio.run(_all(urls))
