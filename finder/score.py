"""Transparent 0-100 score: fixed points per criterion, every point explained in words."""
from __future__ import annotations

CATEGORY = {"exact": (30, True, "Продаёт именно этот товар"),
            "related": (15, True, "Продаёт похожий товар той же группы, нужно уточнить позицию"),
            "unknown": (5, False, "Не удалось проверить ассортимент на сайте")}
REGION = {"local": (20, True, "Находится в нужном городе или регионе"),
          "delivers": (16, True, "На сайте написано, что возит в нужный регион"),
          "unknown": (6, False, "На сайте не сказано, работает ли в нужном регионе"),
          "other_region": (0, False, "Работает в другом регионе")}
SUPPLIER_TYPE = {"manufacturer": (10, True, "Производитель: цена без посредников"),
                 "distributor": (10, True, "Дистрибьютор: широкий ассортимент, регулярные поставки"),
                 "wholesaler": (10, True, "Оптовая компания, работает с бизнесом"),
                 "directory": (5, False, "Страница компании на площадке-каталоге, своего сайта нет"),
                 "other": (5, False, "Тип компании по сайту не ясен"),
                 "retail": (2, False, "Похоже на розничный магазин, опт нужно уточнять")}
FACT_POINTS = {"price": (8, "Есть цена на сайте", "Цены на сайте нет"),
               "min_order": (6, "Указан минимальный заказ", "Минимальный заказ не указан"),
               "delivery": (6, "Описаны условия доставки", "Условия доставки не описаны"),
               "certificates": (5, "Упомянуты сертификаты или декларации", "Про сертификаты на сайте ничего нет")}

FIRST_COUNT, FIRST_MIN, BACKUP_MIN = 3, 60, 45


def score(card: dict) -> dict:
    reasons: list[dict] = []
    total = 0

    def add(points: int, ok: bool, text: str) -> None:
        nonlocal total
        total += points
        reasons.append({"ok": ok, "points": points, "text": text})

    if not card["site_ok"]:
        add(0, False, f"Данные с сайта не получены: {card['site_error']}")
    add(*CATEGORY.get(card["category_fit"], CATEGORY["unknown"]))
    add(*REGION.get(card["region_fit"], REGION["unknown"]))
    add(*SUPPLIER_TYPE.get(card["supplier_type"], SUPPLIER_TYPE["other"]))

    if card["phones"]:
        add(10, True, "Телефон найден на сайте")
    elif card["site_ok"]:
        add(0, False, "Телефона на сайте не нашли")
    if card["emails"]:
        add(5, True, "Почта найдена на сайте")
    elif card["site_ok"]:
        add(0, False, "Почты на сайте не нашли")

    for key, (points, yes, no) in FACT_POINTS.items():
        if card["facts"].get(key):
            add(points, True, yes)
        elif card["site_ok"]:
            add(0, False, no)

    card["score"] = total
    card["reasons"] = reasons
    return card


def rank(cards: list[dict]) -> list[dict]:
    """Sort by score; the best few become "contact first", the rest backup or weak."""
    cards = sorted(cards, key=lambda c: (-c["score"], c["name"]))
    for i, card in enumerate(cards):
        if i < FIRST_COUNT and card["score"] >= FIRST_MIN:
            card["verdict"] = "first"
        elif card["score"] >= BACKUP_MIN:
            card["verdict"] = "backup"
        else:
            card["verdict"] = "weak"
    return cards
