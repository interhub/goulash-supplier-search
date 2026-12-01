"""Whole search: find candidates, download their sites, read them, check facts, score and sort."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from . import discover, extract, fetch, score

MAX_SUPPLIERS = 12


def run(category: str, region: str, *, workers: int = 6, on_progress=lambda m: None) -> list[dict]:
    t0 = time.time()
    on_progress(f"ищу поставщиков в интернете: «{category}», {region}")
    candidates = discover.find(category, region, MAX_SUPPLIERS, on_progress)
    on_progress(f"найдено кандидатов: {len(candidates)} за {time.time() - t0:.0f} с")
    if not candidates:
        return []

    on_progress("скачиваю сайты: страница товара, главная, контакты, доставка, опт")
    sites = fetch.fetch_sites([c.url for c in candidates])
    opened = sum(1 for pages in sites if any(p.ok for p in pages))
    on_progress(f"сайтов открылось: {opened} из {len(candidates)}")

    def one(pair) -> dict | None:
        c, pages = pair
        ok_pages = [p for p in pages if p.ok]
        if not ok_pages:
            on_progress(f"{c.name}: {pages[0].error}")
            return extract.unreachable(c, pages)
        try:
            card = extract.read(c, ok_pages, category, region)
        except Exception as exc:  # one broken site must not stop the whole search
            on_progress(f"{c.name}: не удалось разобрать сайт ({exc.__class__.__name__})")
            pages[0].error = "сайт открылся, но разобрать его не удалось"
            return extract.unreachable(c, pages)
        if card is None:
            on_progress(f"{c.name}: не поставщик этого товара, убран из списка")
            return None
        on_progress(f"{c.name}: прочитано страниц {len(ok_pages)}, телефонов {len(card['phones'])}, "
                    f"почт {len(card['emails'])}")
        return card

    on_progress("читаю сайты и проверяю каждый контакт и факт по тексту страницы")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        cards = [c for c in pool.map(one, zip(candidates, sites)) if c is not None]

    unique: dict[str, dict] = {}
    for card in map(score.score, cards):
        if card["id"] not in unique or card["score"] > unique[card["id"]]["score"]:
            unique[card["id"]] = card
    result = score.rank(list(unique.values()))
    on_progress(f"готово: {len(result)} поставщиков за {time.time() - t0:.0f} с")
    return result
