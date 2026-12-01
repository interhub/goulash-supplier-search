"""Search jobs on disk ($DATA_DIR/jobs/<id>/), one background worker at a time, reuse of recent results."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from . import limits

DATA_DIR = limits.DATA_DIR
JOBS_DIR = DATA_DIR / "jobs"
# The model-answer cache location is read when finder.llm is imported, so set it first.
os.environ.setdefault("FINDER_CACHE", str(DATA_DIR / "cache"))

from finder import pipeline  # noqa: E402

REUSE_SECONDS = 7 * 24 * 3600
LOG_TAIL = 60
HISTORY = 30

_lock = threading.Lock()
_running: str | None = None
_logs: dict[str, list[str]] = {}


class BusyError(Exception):
    """Raised when another search is already running."""


def query_key(category: str, region: str) -> str:
    def norm(s: str) -> str:
        return re.sub(r"\s+", " ", s.lower().replace("ё", "е")).strip(" ,.")
    return f"{norm(category)}|{norm(region)}"


def job_dir(job_id: str) -> Path | None:
    path = JOBS_DIR / job_id
    if len(job_id) == 32 and job_id.isalnum() and path.is_dir():
        return path
    return None


def busy() -> bool:
    return _running is not None


def _read_state(path: Path) -> dict:
    try:
        return json.loads((path / "state.json").read_text())
    except (OSError, ValueError):
        return {}


def _write_state(path: Path, **fields) -> None:
    state = _read_state(path)
    state.update(fields)
    tmp = path / "state.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False))
    tmp.replace(path / "state.json")


def _all_states() -> list[tuple[str, dict]]:
    if not JOBS_DIR.exists():
        return []
    out = [(p.name, _read_state(p)) for p in JOBS_DIR.iterdir() if p.is_dir()]
    return sorted(((i, s) for i, s in out if s), key=lambda x: -x[1].get("created", 0))


def find_recent(category: str, region: str) -> str | None:
    """A finished or running search for the same query: reuse it instead of paying again."""
    key, now = query_key(category, region), time.time()
    for job_id, state in _all_states():
        if state.get("key") == key and state.get("state") in ("queued", "running", "done") \
                and now - state.get("created", 0) < REUSE_SECONDS:
            return job_id
    return None


def start(category: str, region: str, ip: str) -> str:
    """Count the search against the limits and run it in a background thread."""
    global _running
    with _lock:
        if _running is not None:
            raise BusyError("Сейчас идёт другой поиск. Подождите пару минут и попробуйте снова.")
        limits.consume(ip)  # raises LimitError
        job_id = uuid.uuid4().hex
        path = JOBS_DIR / job_id
        path.mkdir(parents=True)
        _running = job_id
        _logs[job_id] = []
        _write_state(path, state="queued", category=category, region=region,
                     key=query_key(category, region), created=time.time())
    threading.Thread(target=_run, args=(job_id, path, category, region), daemon=True).start()
    return job_id


def _run(job_id: str, path: Path, category: str, region: str) -> None:
    global _running
    t0 = time.time()
    log_lock = threading.Lock()

    def progress(msg: str) -> None:
        mins, secs = divmod(int(time.time() - t0), 60)
        line = f"[{mins:02d}:{secs:02d}] {msg}"
        with log_lock:
            _logs[job_id].append(line)
            with (path / "log.txt").open("a") as fh:
                fh.write(line + "\n")

    _write_state(path, state="running")
    try:
        rows = pipeline.run(category, region, on_progress=progress)
        (path / "result.json").write_text(json.dumps(rows, ensure_ascii=False))
        _write_state(path, state="done", finished=time.time(), count=len(rows),
                     first=sum(r["verdict"] == "first" for r in rows))
    except Exception as exc:  # show the failure to the user instead of a silent dead job
        progress(f"ошибка: {exc}")
        _write_state(path, state="error", error="Поиск прервался из-за ошибки. Попробуйте ещё раз.",
                     finished=time.time())
    finally:
        with _lock:
            _running = None


def status(job_id: str) -> dict | None:
    path = job_dir(job_id)
    if path is None:
        return None
    state = _read_state(path)
    if not state:
        return None
    log = _logs.get(job_id)
    if log is None and (path / "log.txt").exists():
        log = (path / "log.txt").read_text().splitlines()
    out = {"state": state["state"], "category": state["category"], "region": state["region"],
           "created": state["created"], "log": (log or [])[-LOG_TAIL:], "error": state.get("error")}
    if state["state"] == "done":
        out["rows"] = rows(job_id)
    return out


def rows(job_id: str) -> list[dict]:
    path = job_dir(job_id)
    if path is None or not (path / "result.json").exists():
        return []
    return json.loads((path / "result.json").read_text())


def history() -> list[dict]:
    out = []
    for job_id, s in _all_states():
        if s.get("state") == "done" and s.get("count"):
            out.append({"id": job_id, "category": s["category"], "region": s["region"],
                        "created": s["created"], "count": s["count"], "first": s.get("first", 0)})
    return out[:HISTORY]


def recover() -> None:
    """Searches left queued or running by a previous process can never finish: mark them failed."""
    for job_id, state in _all_states():
        if state.get("state") in ("queued", "running"):
            _write_state(JOBS_DIR / job_id, state="error",
                         error="Сервер перезапустился во время поиска. Запустите поиск ещё раз.")
