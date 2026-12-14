"""Mocked unit tests for Youth4workProvider and conservative deduplication."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.providers.base import (
    ProviderError,
    ProviderSearchQuery,
    deduplicate_postings,
)
from app.providers.youth4work import Youth4workProvider
from app.schemas import JobPosting


def _make_provider(
    handler: Any,
    *,
    max_retries: int = 0,
    max_pages: int = 10,
) -> Youth4workProvider:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Youth4workProvider(
        base_url="https://mcp.youth4work.com/api/v1/public/tools/search_jobs",
        timeout_seconds=5.0,
        max_retries=max_retries,
        max_pages=max_pages,
        retry_wait_seconds=0.01,
        client=client,
    )


def test_youth4work_success_two_records_and_missing_salary() -> None:
    captured_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "y4w-101",
                        "title": "Data Analyst",
                        "company": "Acme Analytics",
                        "city": "Bangalore",
                        "type": "Full Time",
                        "experienceYears": "1-3",
                        "skills": ["SQL", "Python", "Power BI"],
                        "government": False,
                        "posted": "2026-12-10",
                        "url": "https://www.youth4work.com/jobs/y4w-101",
                    },
                    {
                        "id": "y4w-102",
                        "title": "Junior Data Analyst",
                        "company": "Beta Insights",
                        "city": "Bangalore",
                        "type": "Internship",
                        "experienceYears": 0,
                        "skills": ["Excel", "SQL"],
                        "government": False,
                        "posted": "2 days ago",
                        "url": "https://www.youth4work.com/jobs/y4w-102",
                    },
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
                "browseAll": "https://www.youth4work.com/jobs",
            },
        )

    provider = _make_provider(handler)
    result = provider.search(
        ProviderSearchQuery(query="Data Analyst", location="Bangalore", page=1)
    )

    assert len(captured_payloads) == 1
    assert captured_payloads[0] == {"query": "Data Analyst", "city": "Bangalore", "page": 1}

    assert result.metadata.provider == "youth4work"
    assert result.metadata.page == 1
    assert result.metadata.page_size == 20
    assert result.metadata.has_more is False
    assert result.metadata.reported_total is None
    assert result.metadata.records_retrieved == 2
    assert result.metadata.pages_fetched == 1
    assert result.metadata.browse_all == "https://www.youth4work.com/jobs"

    first, second = result.postings
    assert first.posting_id == "youth4work:y4w-101"
    assert first.source == "youth4work"
    assert first.provider_job_id == "y4w-101"
    assert first.title == "Data Analyst"
    assert first.company == "Acme Analytics"
    assert first.location == "Bangalore"
    assert first.contract_type == "Full Time"
    assert first.experience_years == "1-3"
    assert first.skills == ["SQL", "Python", "Power BI"]
    assert first.is_government is False
    assert first.posted_raw == "2026-12-10"
    assert first.created_at is not None
    assert first.url == "https://www.youth4work.com/jobs/y4w-101"

    # Missing salary must remain unknown/None and never fabricated or inferred.
    for posting in (first, second):
        assert posting.salary_min is None
        assert posting.salary_max is None
        assert posting.salary_currency is None
        assert posting.salary_period == "unknown"
        assert posting.salary_is_predicted is None
        assert posting.is_comparable_disclosed_salary is False

    # Relative posted string is kept as raw text without fabricating a timestamp.
    assert second.experience_years == "0"
    assert second.posted_raw == "2 days ago"
    assert second.created_at is None


def test_youth4work_empty_results() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"jobs": [], "page": 1, "pageSize": 20, "hasMore": False},
        )

    provider = _make_provider(handler)
    result = provider.search(ProviderSearchQuery(query="Underwater Basket Weaver", page=1))

    assert result.postings == []
    assert result.metadata.records_retrieved == 0
    assert result.metadata.has_more is False
    assert result.metadata.pages_fetched == 1


def test_youth4work_country_code_is_stripped_and_lowercased() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [{"id": "1", "title": "Data Analyst", "company": "One"}],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    provider = _make_provider(handler)

    padded = provider.search(ProviderSearchQuery(query="Data Analyst", country=" IN "))
    assert padded.postings[0].country_code == "in"

    mixed_case = provider.search(ProviderSearchQuery(query="Data Analyst", country="Gb"))
    assert mixed_case.postings[0].country_code == "gb"

    # Non-2-letter or missing country codes are not stored at all.
    assert provider.search(ProviderSearchQuery(query="Data Analyst", country="India")).postings[
        0
    ].country_code is None
    assert provider.search(ProviderSearchQuery(query="Data Analyst")).postings[0].country_code is None


def test_youth4work_missing_optional_fields_and_malformed_record_skipped() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    "not-a-dict",
                    {"id": "bad-no-title", "company": "Missing Title Corp"},
                    {"title": "Analyst"},
                ],
                "page": 1,
                "pageSize": 10,
                "hasMore": False,
            },
        )

    provider = _make_provider(handler)
    result = provider.search(ProviderSearchQuery(query="Analyst", page=1))

    assert len(result.postings) == 1
    posting = result.postings[0]
    assert posting.posting_id.startswith("youth4work:anon:")
    assert posting.provider_job_id is None
    assert posting.title == "Analyst"
    assert posting.company is None
    assert posting.location is None
    assert posting.experience_years is None
    assert posting.skills == []
    assert posting.is_government is None
    assert posting.salary_period == "unknown"


def test_youth4work_has_more_false_avoids_extra_calls_even_with_higher_limit() -> None:
    call_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {"id": "1", "title": "Data Analyst", "company": "One", "city": "Bangalore"}
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    provider = _make_provider(handler)
    result = provider.search(
        ProviderSearchQuery(query="Data Analyst", location="Bangalore", page=1, limit=50)
    )

    assert call_count == 1
    assert result.metadata.pages_fetched == 1
    assert result.metadata.has_more is False
    assert result.metadata.records_retrieved == 1


def test_youth4work_pagination_respects_limit_and_reports_total_separately() -> None:
    pages_requested: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        page = body["page"]
        pages_requested.append(page)
        if page == 1:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {"id": "1", "title": "Data Analyst 1", "company": "Co A", "city": "Bangalore"},
                        {"id": "2", "title": "Data Analyst 2", "company": "Co B", "city": "Bangalore"},
                    ],
                    "page": 1,
                    "pageSize": 2,
                    "total": 10,
                    "hasMore": True,
                },
            )
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {"id": "3", "title": "Data Analyst 3", "company": "Co C", "city": "Bangalore"},
                    {"id": "4", "title": "Data Analyst 4", "company": "Co D", "city": "Bangalore"},
                ],
                "page": 2,
                "pageSize": 2,
                "total": 10,
                "hasMore": True,
            },
        )

    provider = _make_provider(handler)
    result = provider.search(
        ProviderSearchQuery(query="Data Analyst", location="Bangalore", page=1, limit=3)
    )

    assert pages_requested == [1, 2]
    assert result.metadata.pages_fetched == 2
    assert result.metadata.reported_total == 10
    assert result.metadata.records_retrieved == 3
    assert [p.provider_job_id for p in result.postings] == ["1", "2", "3"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-valid-json"),
        httpx.Response(200, json=["unexpected-top-level-list"]),
        httpx.Response(200, json={"jobs": "should-be-a-list"}),
    ],
)
def test_youth4work_invalid_response_raises_provider_error(response: httpx.Response) -> None:
    provider = _make_provider(lambda _req: response)
    with pytest.raises(ProviderError):
        provider.search(ProviderSearchQuery(query="Data Analyst"))


@pytest.mark.parametrize(
    "payload",
    [
        # Recognized list key explicitly set to null.
        {"jobs": None, "page": 1, "pageSize": 20, "hasMore": False},
        # Pagination envelope with no recognizable list key at all.
        {"page": 1, "hasMore": False},
    ],
)
def test_youth4work_zero_listings_is_successful_empty_search(payload: dict[str, Any]) -> None:
    provider = _make_provider(lambda _req: httpx.Response(200, json=payload))
    result = provider.search(ProviderSearchQuery(query="Underwater Basket Weaver", page=1))

    assert result.postings == []
    assert result.metadata.records_retrieved == 0
    assert result.metadata.pages_fetched == 1


def test_youth4work_http_error_raises_provider_error() -> None:
    provider = _make_provider(lambda _req: httpx.Response(503, json={"error": "unavailable"}))
    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst"))
    assert exc_info.value.status_code == 503


def test_youth4work_timeout_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider = _make_provider(handler, max_retries=1)
    with pytest.raises(ProviderError, match="timed out"):
        provider.search(ProviderSearchQuery(query="Data Analyst"))


def test_deduplication_provider_id_cross_provider_and_unrelated_preservation() -> None:
    p1 = JobPosting(
        posting_id="youth4work:101",
        source="youth4work",
        provider_job_id="101",
        title="Data Analyst",
        company="Acme Analytics",
        location="Bangalore",
        url="https://youth4work.example/101",
        skills=["SQL"],
    )
    # Same provider + ID duplicate
    p1_dup = JobPosting(
        posting_id="youth4work:101",
        source="youth4work",
        provider_job_id="101",
        title="Data Analyst",
        company="Acme Analytics",
        location="Bangalore",
        url="https://youth4work.example/101",
        skills=["Python"],
    )
    # Cross-provider duplicate (matching title, company, location)
    p1_other_provider = JobPosting(
        posting_id="other:999",
        source="other_board",
        provider_job_id="999",
        title="Data Analyst!",
        company="Acme Analytics",
        location="Bangalore",
        url="https://other.example/999",
        skills=["Tableau"],
    )
    # Unrelated posting with same title + location, different company -> MUST NOT merge
    p_diff_company = JobPosting(
        posting_id="youth4work:202",
        source="youth4work",
        provider_job_id="202",
        title="Data Analyst",
        company="Different Corp",
        location="Bangalore",
    )
    # Unrelated postings with same title + location, missing company -> MUST NOT merge
    p_no_company_a = JobPosting(
        posting_id="youth4work:301",
        source="youth4work",
        provider_job_id="301",
        title="Data Analyst",
        company=None,
        location="Bangalore",
    )
    p_no_company_b = JobPosting(
        posting_id="other:302",
        source="other_board",
        provider_job_id="302",
        title="Data Analyst",
        company=None,
        location="Bangalore",
    )

    deduped, removed = deduplicate_postings(
        [p1, p1_dup, p1_other_provider, p_diff_company, p_no_company_a, p_no_company_b]
    )

    assert removed == 2
    assert len(deduped) == 4
    merged_primary = deduped[0]
    assert merged_primary.skills == ["SQL", "Python", "Tableau"]
    assert [(a.source, a.provider_job_id) for a in merged_primary.source_attributions] == [
        ("youth4work", "101"),
        ("other_board", "999"),
    ]
