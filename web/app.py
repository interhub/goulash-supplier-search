"""HTTP routes for the food supplier search service."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import export, jobs, limits, notes

WEB = Path(__file__).resolve().parent

app = FastAPI(title="Поиск поставщиков", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
jobs.recover()


class SearchIn(BaseModel):
    category: str = Field(min_length=2, max_length=80)
    region: str = Field(min_length=2, max_length=60)


class NoteIn(BaseModel):
    status: str
    note: str = Field(default="", max_length=notes.NOTE_MAX)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB / "templates" / "index.html")


@app.get("/api/status")
def status() -> dict:
    return {"runs_used": limits.runs_used(), "runs_limit": limits.MAX_RUNS, "busy": jobs.busy()}


@app.get("/api/history")
def history() -> list[dict]:
    return jobs.history()


@app.post("/api/search")
def search(body: SearchIn, request: Request) -> dict:
    category, region = _clean(body.category), _clean(body.region)
    recent = jobs.find_recent(category, region)
    if recent:
        return {"job_id": recent, "reused": True}
    ip = limits.client_ip(request.headers, request.client.host if request.client else None)
    try:
        return {"job_id": jobs.start(category, region, ip), "reused": False}
    except jobs.BusyError as exc:
        raise HTTPException(409, str(exc))
    except limits.LimitError as exc:
        raise HTTPException(429, str(exc))


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict:
    out = jobs.status(job_id)
    if out is None:
        raise HTTPException(404, "Поиск не найден.")
    if "rows" in out:
        out["notes"] = notes.get_many([r["id"] for r in out["rows"]])
    return out


@app.put("/api/notes/{supplier:path}")
def save_note(supplier: str, body: NoteIn) -> dict:
    if not supplier or len(supplier) > 300:
        raise HTTPException(400, "Неизвестный поставщик.")
    try:
        return notes.save(supplier, body.status, body.note)
    except ValueError:
        raise HTTPException(400, "Неизвестный статус.")


@app.get("/api/jobs/{job_id}/export.{fmt}")
def job_export(job_id: str, fmt: str) -> Response:
    state = jobs.status(job_id)
    if state is None or state["state"] != "done" or fmt not in ("csv", "xlsx"):
        raise HTTPException(404, "Нет готового результата.")
    rows = state["rows"]
    marks = notes.get_many([r["id"] for r in rows])
    title = f"Поставщики - {state['category']} - {state['region']}"
    if fmt == "csv":
        body, media = export.to_csv(rows, marks), "text/csv; charset=utf-8"
    else:
        body = export.to_xlsx(rows, marks, title)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    name = quote(f"{title}.{fmt}")
    return Response(body, media_type=media,
                    headers={"Content-Disposition": f"attachment; filename=suppliers.{fmt}; filename*=UTF-8''{name}"})
