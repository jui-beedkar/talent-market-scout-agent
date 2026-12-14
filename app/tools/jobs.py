"""Provider-independent LangChain job search tool."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import tool
from pydantic import ValidationError

from app.providers.base import ProviderSearchQuery
from app.providers.registry import ProviderRegistry, get_default_registry


def execute_search_jobs(
    *,
    query: str,
    location: str | None = None,
    country: str | None = None,
    provider: str | None = None,
    page: int = 1,
    limit: int | None = None,
    registry: ProviderRegistry | None = None,
) -> dict[str, Any]:
    """Run a provider-independent job search and return JSON-serializable results.

    ``provider=None`` fans out to every registered provider that covers the resolved
    market; provider selection stays inside the registry layer.
    """
    active_registry = registry or get_default_registry()

    try:
        search_query = ProviderSearchQuery(
            query=query,
            location=location,
            country=country,
            page=page,
            limit=limit,
        )
        result = active_registry.search(search_query, providers=provider, deduplicate=True)
    except (ValidationError, ValueError) as exc:
        return {
            "ok": False,
            "error": str(exc),
            "query": {
                "query": query,
                "location": location,
                "country": country,
                "provider": provider,
                "page": page,
                "limit": limit,
            },
            "raw_count": 0,
            "deduplicated_count": 0,
            "duplicates_removed": 0,
            "sources": [],
            "postings": [],
        }

    has_records = result.deduplicated_count > 0
    all_errored = bool(result.sources) and all(bool(src.errors) for src in result.sources)

    return {
        "ok": has_records or not all_errored,
        "query": search_query.model_dump(mode="json"),
        "raw_count": result.raw_count,
        "deduplicated_count": result.deduplicated_count,
        "duplicates_removed": result.duplicates_removed,
        "sources": [src.model_dump(mode="json") for src in result.sources],
        "postings": [posting.model_dump(mode="json") for posting in result.postings],
    }


@tool("search_jobs")
def search_jobs(
    query: str,
    location: str | None = None,
    country: str | None = None,
    provider: str | None = None,
    page: int = 1,
    limit: int | None = None,
) -> str:
    """Search real job postings across registered providers and return normalized records.

    Args:
        query: Target role title or search keywords (e.g. "Data Analyst").
        location: Target city or region (e.g. "Bangalore").
        country: Optional 2-letter country/market code (e.g. "in", "us").
        provider: Deprecated and ignored. Every eligible registered provider that
            covers the resolved market is always queried; provider fan-out cannot
            be restricted through tool arguments. The argument is still accepted so
            existing callers that send it keep validating.
        page: 1-based starting page number.
        limit: Optional maximum number of records to retrieve across pages.
    """
    # ``provider`` is intentionally NOT forwarded: provider selection is deterministic
    # and lives entirely in the registry layer, so the LLM cannot narrow fan-out.
    payload = execute_search_jobs(
        query=query,
        location=location,
        country=country,
        page=page,
        limit=limit,
    )
    return json.dumps(payload, ensure_ascii=False)
