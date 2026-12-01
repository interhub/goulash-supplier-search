"""Usage limits: a global run budget and a per-IP daily cap, persisted in $DATA_DIR/usage.json."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
MAX_RUNS = int(os.environ.get("MAX_RUNS", "40"))
PER_IP_RUNS = int(os.environ.get("PER_IP_RUNS", "5"))
PER_IP_WINDOW = 24 * 3600

_lock = threading.Lock()
_path = DATA_DIR / "usage.json"


class LimitError(Exception):
    """Raised when a new search would exceed a limit."""


def _load() -> dict:
    if _path.exists():
        try:
            return json.loads(_path.read_text())
        except (OSError, ValueError):
            pass
    return {"runs_used": 0, "ips": {}}


def _save(data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(_path)


def client_ip(headers, client_host: str | None) -> str:
    """The address the reverse proxy saw. Its own header wins; in X-Forwarded-For the proxy appends
    the real address last, while earlier entries can be typed in by the client."""
    real = headers.get("x-real-ip", "").strip()
    last = headers.get("x-forwarded-for", "").split(",")[-1].strip()
    return real or last or client_host or "unknown"


def _ip_key(ip: str) -> str:
    # Store a hash, not the raw address.
    return hashlib.sha256(ip.encode()).hexdigest()[:16]


def _recent(stamps: list[float], now: float) -> list[float]:
    return [t for t in stamps if now - t < PER_IP_WINDOW]


def runs_used() -> int:
    with _lock:
        return _load()["runs_used"]


def check(ip: str) -> None:
    """Raise LimitError if a search from this IP would go over a limit. Does not count anything."""
    with _lock:
        _check(_load(), ip, time.time())


def _check(data: dict, ip: str, now: float) -> None:
    if data["runs_used"] >= MAX_RUNS:
        raise LimitError(f"Лимит демо-версии исчерпан: сделано {MAX_RUNS} новых поисков из {MAX_RUNS}. "
                         "Готовые поиски из списка ниже открываются без ограничений.")
    if len(_recent(data["ips"].get(_ip_key(ip), []), now)) >= PER_IP_RUNS:
        raise LimitError(f"С вашего адреса уже было {PER_IP_RUNS} новых поисков за сутки. "
                         "Попробуйте завтра или откройте готовые поиски из списка ниже.")


def consume(ip: str) -> None:
    """Check the limits again and count one accepted search for this IP."""
    with _lock:
        data, now = _load(), time.time()
        _check(data, ip, now)
        key = _ip_key(ip)
        data["runs_used"] += 1
        data["ips"][key] = _recent(data["ips"].get(key, []), now) + [now]
        data["ips"] = {k: v for k, v in data["ips"].items() if _recent(v, now)}
        _save(data)
