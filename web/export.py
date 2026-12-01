"""Search result as a CSV or Excel table, with the buyer's statuses and notes."""
from __future__ import annotations

import csv
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

VERDICT = {"first": "Связаться первым", "backup": "Запасной вариант", "weak": "Проверить вручную"}
TYPE = {"manufacturer": "Производитель", "distributor": "Дистрибьютор", "wholesaler": "Оптовая компания",
        "retail": "Розничный магазин", "directory": "Страница на площадке", "other": "Не ясно"}
REGION = {"local": "В нужном регионе", "delivers": "Возит в нужный регион", "unknown": "Не указано",
          "other_region": "Другой регион"}
STATUS = {"new": "Новый", "contacted": "Написал", "interested": "Интересен", "rejected": "Отказ"}
COLUMNS = ["Оценка", "Решение", "Поставщик", "Тип", "Что поставляет", "Город", "Работа в регионе",
           "Телефоны", "Почта", "Сайт", "Минимальный заказ", "Цена", "Сертификаты", "Доставка",
           "Почему такая оценка", "Статус", "Заметка", "Источник"]
WIDTHS = [8, 18, 28, 18, 40, 16, 22, 24, 28, 30, 28, 28, 34, 40, 60, 12, 30, 40]


def _fact(card: dict, key: str) -> str:
    f = card["facts"].get(key)
    return f["value"] if f else ""


def table(rows: list[dict], notes: dict[str, dict]) -> list[list]:
    out = []
    for r in rows:
        n = notes.get(r["id"], {})
        reasons = "; ".join(("+ " if x["ok"] else "- ") + x["text"] for x in r["reasons"])
        out.append([
            r["score"], VERDICT[r["verdict"]], r["name"], TYPE.get(r["supplier_type"], ""), r["products"],
            r["city"], REGION.get(r["region_fit"], ""), ", ".join(p["value"] for p in r["phones"]),
            ", ".join(e["value"] for e in r["emails"]), r["site"], _fact(r, "min_order"), _fact(r, "price"),
            _fact(r, "certificates"), _fact(r, "delivery"), reasons, STATUS.get(n.get("status", "new")),
            n.get("note", ""), r["url"],
        ])
    return out


def to_csv(rows: list[dict], notes: dict[str, dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(COLUMNS)
    w.writerows(table(rows, notes))
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel opens Cyrillic correctly


def to_xlsx(rows: list[dict], notes: dict[str, dict], title: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Поставщики"
    ws.append(COLUMNS)
    for row in table(rows, notes):
        ws.append(row)
    thin = Side(style="thin", color="B8B8B8")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EEF2EC")
    for row in ws.iter_rows():
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for i, width in enumerate(WIDTHS, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = width
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    wb.properties.title = title
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
