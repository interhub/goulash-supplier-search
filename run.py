"""Command-line search: python run.py "сыр моцарелла" "Москва" > result.json"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

env = Path(__file__).resolve().parent / ".env"
if env.exists():
    for line in env.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key, value)

from finder import llm, pipeline  # noqa: E402


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit('usage: python run.py "<product category>" "<city or region>"')
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rows = pipeline.run(sys.argv[1], sys.argv[2], on_progress=lambda m: print(m, file=sys.stderr))
    print(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f"usage: {llm.usage}", file=sys.stderr)


if __name__ == "__main__":
    main()
