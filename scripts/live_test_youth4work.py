"""Controlled single-request live verification against Youth4work public API."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.tools.jobs import search_jobs  # noqa: E402


def main() -> int:
    raw_json = search_jobs.invoke(
        {
            "query": "Data Analyst",
            "location": "Bangalore",
            "country": "in",
            "provider": "youth4work",
            "page": 1,
        }
    )
    parsed = json.loads(raw_json)
    print(json.dumps(parsed, indent=2, ensure_ascii=False))
    return 0 if parsed.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
