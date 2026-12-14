"""Controlled single-request live verification against the Adzuna Jobs API.

This script is intentionally limited to exactly ONE HTTP request and ONE attempt
(``max_retries=0``, ``max_pages=1``) so the account's limited test-call allowance
is not consumed. It never prints credentials.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.providers.adzuna import AdzunaProvider  # noqa: E402
from app.providers.base import ProviderError, ProviderSearchQuery  # noqa: E402


def main() -> int:
    settings = get_settings()
    seen_status: list[int] = []
    client = httpx.Client(
        timeout=settings.adzuna_timeout_seconds,
        event_hooks={"response": [lambda response: seen_status.append(response.status_code)]},
    )
    # max_retries=0 -> a single attempt; max_pages=1 -> a single page.
    provider = AdzunaProvider(max_retries=0, max_pages=1, client=client)

    if not provider.is_configured:
        print("Adzuna is not configured: set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env.")
        return 2

    query = ProviderSearchQuery(
        query="Data Analyst",
        location="Bangalore",
        country="in",
        page=1,
        limit=50,
    )
    country = query.country if query.country else provider.default_country
    print(f"provider         : {provider.name}")
    print(f"country endpoint : {provider.base_url}/{str(country).lower()}/search/1")

    try:
        result = provider.search(query)
    except ProviderError as exc:
        print(f"http status      : {exc.status_code}")
        print("result           : FAILED")
        print(f"retryable        : {exc.retryable}")
        print(f"error            : {settings.redact_secrets(exc.message)}")
        return 1

    http_status = seen_status[0] if seen_status else 200
    with_salary = sum(1 for posting in result.postings if posting.has_salary)
    disclosed = sum(1 for posting in result.postings if posting.is_comparable_disclosed_salary)

    print(f"http status      : {http_status}")
    print(f"jobs returned    : {result.metadata.records_retrieved}")
    print(f"reported total   : {result.metadata.reported_total}")
    print(f"pages fetched    : {result.metadata.pages_fetched}")
    print(f"salary present   : {with_salary} (comparable disclosed: {disclosed})")
    print("sample postings  :")
    for posting in result.postings[:5]:
        print(
            f"  - {posting.title} | {posting.company or 'unknown employer'} "
            f"| {posting.location or 'location unspecified'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
