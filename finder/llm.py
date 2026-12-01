"""Thin wrapper over the OpenAI Responses API: structured output, web search and a disk cache."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path

from openai import OpenAI

MODEL = os.environ.get("FINDER_MODEL", "gpt-5.5")
CACHE_DIR = Path(os.environ.get("FINDER_CACHE", Path(__file__).resolve().parent.parent / ".cache")) / "llm"
POLL_SECONDS = 2

log = logging.getLogger("finder.llm")
logging.getLogger("httpx").setLevel(logging.WARNING)
_client: OpenAI | None = None
_usage_lock = threading.Lock()
usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cached_calls": 0}


def client() -> OpenAI:
    global _client
    if _client is None:
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not set (put it in the environment or in a .env file)")
        _client = OpenAI()
    return _client


def _cache_path(payload: dict) -> Path:
    key = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return CACHE_DIR / f"{key}.json"


def _sources(resp) -> list[str]:
    """URLs the model actually saw: web search sources plus citation annotations."""
    urls: list[str] = []
    for item in resp.output:
        if item.type == "web_search_call":
            action = getattr(item, "action", None)
            for src in getattr(action, "sources", None) or []:
                if getattr(src, "url", None):
                    urls.append(src.url)
        elif item.type == "message":
            for part in item.content:
                for ann in getattr(part, "annotations", None) or []:
                    if getattr(ann, "url", None):
                        urls.append(ann.url)
    return urls


def _call(payload: dict, tag: str, timeout: float) -> dict:
    """Run one request in background mode (long calls survive dropped connections) and cache it.

    A request that hangs longer than `timeout` seconds is cancelled and sent again: a fresh one
    usually finishes in seconds."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(payload)
    if path.exists():
        with _usage_lock:
            usage["cached_calls"] += 1
        return json.loads(path.read_text())
    for attempt in range(3):
        try:
            t0 = time.time()
            resp = client().responses.create(**payload, background=True)
            while resp.status in ("queued", "in_progress"):
                if time.time() - t0 > timeout:
                    client().responses.cancel(resp.id)
                    raise TimeoutError(f"no answer in {timeout:.0f}s")
                time.sleep(POLL_SECONDS)
                resp = client().responses.retrieve(resp.id, include=payload.get("include") or [])
            if resp.status != "completed":
                raise RuntimeError(f"response {resp.id} ended with status {resp.status}: {resp.error}")
            out = {"tag": tag, "text": resp.output_text, "sources": _sources(resp)}
            u = resp.usage
            with _usage_lock:
                usage["calls"] += 1
                usage["input_tokens"] += u.input_tokens
                usage["output_tokens"] += u.output_tokens
            log.info("llm %s: %s in / %s out, %.0fs", tag, u.input_tokens, u.output_tokens, time.time() - t0)
            path.write_text(json.dumps(out, ensure_ascii=False))
            return out
        except Exception as exc:  # network or rate limit: back off and retry
            if attempt == 2:
                raise
            log.warning("llm %s: retry after error %r", tag, exc)
            time.sleep(4 * (attempt + 1))
    raise RuntimeError("unreachable")


def _format(schema: dict) -> dict:
    return {"format": {"type": "json_schema", "name": "result", "schema": schema, "strict": True}}


def json_call(system: str, user: str, schema: dict, *, effort: str = "low", tag: str = "",
              timeout: float = 60) -> dict:
    payload = {
        "model": MODEL,
        "reasoning": {"effort": effort},
        "input": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "text": _format(schema),
    }
    return json.loads(_call(payload, tag, timeout)["text"])


def search_call(system: str, user: str, schema: dict, *, city: str = "", effort: str = "low",
                tag: str = "", timeout: float = 150) -> tuple[dict, list[str]]:
    """Let the model use web search; returns the structured answer and every URL it saw."""
    location = {"type": "approximate", "country": "RU"}
    if city:
        location["city"] = city
    payload = {
        "model": MODEL,
        "reasoning": {"effort": effort},
        "tools": [{"type": "web_search", "user_location": location}],
        "include": ["web_search_call.action.sources"],
        "input": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "text": _format(schema),
    }
    out = _call(payload, tag, timeout)
    return json.loads(out["text"]), out["sources"]
