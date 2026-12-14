"""Mocked unit tests for AdzunaProvider and multi-provider fan-out behaviour."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.providers.adzuna import ADZUNA_COUNTRY_CODES, AdzunaProvider
from app.providers.base import ProviderError, ProviderSearchQuery
from app.providers.registry import ProviderRegistry
from app.providers.youth4work import Youth4workProvider
from app.tools.jobs import execute_search_jobs


def _adzuna_job(
    job_id: str,
    *,
    title: str = "Data Analyst",
    company: str | None = "Acme Analytics",
    location: str | None = "Bangalore",
    **extra: Any,
) -> dict[str, Any]:
    record: dict[str, Any] = {"id": job_id, "title": title}
    if company is not None:
        record["company"] = {"display_name": company}
    if location is not None:
        record["location"] = {"display_name": location}
    record.update(extra)
    return record


def _make_provider(
    handler: Any,
    *,
    app_id: str = "test-app-id",
    app_key: str = "test-app-key",
    default_country: str = "us",
    max_retries: int = 0,
    max_pages: int = 5,
) -> AdzunaProvider:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return AdzunaProvider(
        app_id=app_id,
        app_key=app_key,
        default_country=default_country,
        timeout_seconds=5.0,
        max_retries=max_retries,
        max_pages=max_pages,
        retry_wait_seconds=0.01,
        client=client,
    )


def _youth4work(handler: Any) -> Youth4workProvider:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Youth4workProvider(client=client, max_retries=0)


def test_adzuna_success_normalizes_records() -> None:
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        return httpx.Response(
            200,
            json={
                "count": 2,
                "results": [
                    {
                        "id": "a-101",
                        "title": "Data Analyst",
                        "description": "Analyse hiring data.",
                        "created": "2026-12-10T09:30:00Z",
                        "redirect_url": "https://www.adzuna.co.in/land/ad/a-101",
                        "company": {"display_name": "Acme Analytics"},
                        "location": {"display_name": "Bangalore, Karnataka"},
                        "category": {"label": "IT Jobs", "tag": "it-jobs"},
                        "contract_type": "permanent",
                        "contract_time": "full_time",
                        "salary_min": 900000,
                        "salary_max": 1200000,
                        "salary_is_predicted": 0,
                    },
                    _adzuna_job("a-102", title="Junior Data Analyst", company="Beta Insights"),
                ],
            },
        )

    provider = _make_provider(handler)
    result = provider.search(
        ProviderSearchQuery(query="Data Analyst", location="Bangalore", country="in", page=1)
    )

    request = seen_requests[0]
    assert request.method == "GET"
    assert request.url.path == "/v1/api/jobs/in/search/1"
    assert request.url.params["what"] == "Data Analyst"
    assert request.url.params["where"] == "Bangalore"
    assert request.url.params["results_per_page"] == "50"

    assert result.metadata.provider == "adzuna"
    assert result.metadata.reported_total == 2
    assert result.metadata.records_retrieved == 2
    assert result.metadata.pages_fetched == 1

    first = result.postings[0]
    assert first.posting_id == "adzuna:a-101"
    assert first.source == "adzuna"
    assert first.provider_job_id == "a-101"
    assert first.title == "Data Analyst"
    assert first.company == "Acme Analytics"
    assert first.location == "Bangalore, Karnataka"
    assert first.country_code == "in"
    assert first.category == "IT Jobs"
    assert first.contract_type == "permanent"
    assert first.contract_time == "full_time"
    assert first.url == "https://www.adzuna.co.in/land/ad/a-101"
    assert first.posted_raw == "2026-12-10T09:30:00Z"
    assert first.created_at is not None
    assert first.salary_min == 900000.0
    assert first.salary_max == 1200000.0
    assert first.salary_is_predicted is False
    # Adzuna supplies no currency or pay period, so neither may be invented.
    assert first.salary_currency is None
    assert first.salary_period == "unknown"
    assert first.is_comparable_disclosed_salary is False
    assert first.source_attributions[0].source == "adzuna"
    assert first.source_attributions[0].url == "https://www.adzuna.co.in/land/ad/a-101"


def test_adzuna_empty_response_is_successful() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"count": 0, "results": []})

    provider = _make_provider(handler)
    result = provider.search(ProviderSearchQuery(query="Underwater Basket Weaver", country="in"))

    assert result.postings == []
    assert result.metadata.records_retrieved == 0
    assert result.metadata.reported_total == 0
    assert result.metadata.pages_fetched == 1
    assert result.metadata.has_more is False
    assert result.metadata.errors == []
    assert calls == 1


def test_adzuna_missing_optional_fields_and_malformed_record_skipped() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "count": 3,
                "results": [
                    "not-a-dict",
                    {"id": "no-title", "company": {"display_name": "Missing Title Corp"}},
                    _adzuna_job("a-9", company=None, location=None),
                ],
            },
        )

    provider = _make_provider(handler)
    result = provider.search(ProviderSearchQuery(query="Analyst", country="in"))

    assert len(result.postings) == 1
    posting = result.postings[0]
    assert posting.provider_job_id == "a-9"
    assert posting.company is None
    assert posting.location is None
    assert posting.category is None
    assert posting.contract_type is None
    assert posting.created_at is None
    assert posting.description == ""


def test_adzuna_missing_salary_stays_unknown_and_never_inferred() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 1, "results": [_adzuna_job("a-1")]})

    provider = _make_provider(handler)
    result = provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))

    posting = result.postings[0]
    assert posting.has_salary is False
    assert posting.salary_min is None
    assert posting.salary_max is None
    assert posting.salary_currency is None
    assert posting.salary_period == "unknown"
    assert posting.salary_is_predicted is None


def test_adzuna_country_specific_endpoint_selection() -> None:
    seen_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        return httpx.Response(200, json={"count": 0, "results": []})

    provider = _make_provider(handler, default_country="gb")

    provider.search(ProviderSearchQuery(query="Data Analyst", location="London"))
    assert seen_paths[-1] == "/v1/api/jobs/gb/search/1"

    provider.search(ProviderSearchQuery(query="Data Analyst", location="Bangalore"))
    assert seen_paths[-1] == "/v1/api/jobs/in/search/1"

    provider.search(ProviderSearchQuery(query="Data Analyst", country="US", location="Remote"))
    assert seen_paths[-1] == "/v1/api/jobs/us/search/1"

    # No explicit country and no inferable location falls back to the configured default.
    provider.search(ProviderSearchQuery(query="Data Analyst"))
    assert seen_paths[-1] == "/v1/api/jobs/gb/search/1"


def test_adzuna_pagination_reports_total_separately_from_retrieved() -> None:
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.path.rsplit("/", 1)[-1]
        requested_pages.append(page)
        if page == "1":
            records = [_adzuna_job(str(index)) for index in range(50)]
        else:
            records = [_adzuna_job(str(index)) for index in range(50, 60)]
        return httpx.Response(200, json={"count": 60, "results": records})

    provider = _make_provider(handler)
    result = provider.search(ProviderSearchQuery(query="Data Analyst", country="in", page=1))

    assert requested_pages == ["1", "2"]
    assert result.metadata.pages_fetched == 2
    assert result.metadata.reported_total == 60
    assert result.metadata.records_retrieved == 60
    assert result.metadata.has_more is False


def test_adzuna_limit_caps_records_and_flags_has_more() -> None:
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.path.rsplit("/", 1)[-1]
        requested_pages.append(page)
        assert request.url.params["results_per_page"] == "10"
        return httpx.Response(
            200,
            json={"count": 500, "results": [_adzuna_job(str(i)) for i in range(10)]},
        )

    provider = _make_provider(handler)
    result = provider.search(
        ProviderSearchQuery(query="Data Analyst", country="in", page=1, limit=10)
    )

    assert requested_pages == ["1"]
    assert result.metadata.records_retrieved == 10
    assert result.metadata.reported_total == 500
    assert result.metadata.has_more is True


def test_adzuna_invalid_json_raises_provider_error() -> None:
    provider = _make_provider(lambda _req: httpx.Response(200, content=b"not-valid-json"))
    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))

    assert exc_info.value.retryable is False
    assert "invalid JSON" in exc_info.value.message


def test_adzuna_malformed_results_shape_raises_provider_error() -> None:
    provider = _make_provider(
        lambda _req: httpx.Response(200, json={"count": 1, "results": "should-be-a-list"})
    )
    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))

    assert exc_info.value.retryable is False
    assert "results" in exc_info.value.message


def test_adzuna_http_429_is_retryable_provider_error() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, json={"error": "too many requests"})

    provider = _make_provider(handler, max_retries=1)
    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))

    assert attempts == 2
    assert exc_info.value.status_code == 429
    assert exc_info.value.retryable is True


@pytest.mark.parametrize("status_code", [500, 503])
def test_adzuna_http_5xx_is_retryable_provider_error(status_code: int) -> None:
    provider = _make_provider(lambda _req: httpx.Response(status_code, json={"error": "boom"}))
    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))

    assert exc_info.value.status_code == status_code
    assert exc_info.value.retryable is True


def test_adzuna_http_4xx_is_not_retryable() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(401, json={"error": "unauthorized"})

    provider = _make_provider(handler, max_retries=2)
    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))

    assert attempts == 1
    assert exc_info.value.status_code == 401
    assert exc_info.value.retryable is False


def test_adzuna_timeout_raises_provider_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    provider = _make_provider(handler, max_retries=1)
    with pytest.raises(ProviderError, match="timed out"):
        provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))


def test_adzuna_missing_credentials_reports_not_configured() -> None:
    provider = AdzunaProvider(app_id="", app_key="", default_country="us")

    assert provider.is_configured is False
    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst", country="in"))

    assert "not configured" in exc_info.value.message
    assert exc_info.value.retryable is False


def test_adzuna_unsupported_country_reports_coverage_limitation() -> None:
    provider = _make_provider(lambda _req: httpx.Response(200, json={"count": 0, "results": []}))

    with pytest.raises(ProviderError) as exc_info:
        provider.search(ProviderSearchQuery(query="Data Analyst", country="jp"))

    assert "coverage limitation" in exc_info.value.message
    assert "JP" in exc_info.value.message
    assert exc_info.value.retryable is False


def test_adzuna_country_coverage_mapping_is_explicit() -> None:
    assert {"in", "us", "gb", "ca", "au", "sg", "de"} <= ADZUNA_COUNTRY_CODES
    assert AdzunaProvider.supported_countries == ADZUNA_COUNTRY_CODES


def test_registry_fans_out_adzuna_and_youth4work_and_deduplicates() -> None:
    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/api/jobs/in/search/1"
        return httpx.Response(
            200,
            json={
                "count": 1,
                "results": [
                    {
                        "id": "a-1",
                        "title": "Data Analyst",
                        "company": {"display_name": "Acme Analytics"},
                        "location": {"display_name": "Bangalore"},
                        "redirect_url": "https://adzuna.example/a-1",
                    }
                ],
            },
        )

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "y-1",
                        "title": "Data Analyst",
                        "company": "Acme Analytics",
                        "city": "Bangalore",
                        "url": "https://y4w.example/y-1",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(
        AdzunaProvider(
            app_id="test-app-id",
            app_key="test-app-key",
            default_country="us",
            max_retries=0,
            client=httpx.Client(transport=httpx.MockTransport(adzuna_handler)),
        )
    )
    registry.register(_youth4work(youth4work_handler))

    payload = execute_search_jobs(
        query="Data Analyst", location="Bangalore", country="in", registry=registry
    )

    assert payload["ok"] is True
    assert payload["raw_count"] == 2
    assert payload["deduplicated_count"] == 1
    assert payload["duplicates_removed"] == 1
    assert {src["provider"] for src in payload["sources"]} == {"adzuna", "youth4work"}
    by_provider = {src["provider"]: src for src in payload["sources"]}
    assert by_provider["adzuna"]["records_retrieved"] == 1
    assert by_provider["youth4work"]["records_retrieved"] == 1

    attributions = payload["postings"][0]["source_attributions"]
    assert {attr["source"] for attr in attributions} == {"adzuna", "youth4work"}
    assert {attr["url"] for attr in attributions} == {
        "https://adzuna.example/a-1",
        "https://y4w.example/y-1",
    }


def test_registry_isolates_one_failing_provider_from_a_successful_one() -> None:
    def failing_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "y-1",
                        "title": "Data Analyst",
                        "company": "Acme Analytics",
                        "city": "Bangalore",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(
        AdzunaProvider(
            app_id="test-app-id",
            app_key="test-app-key",
            default_country="us",
            max_retries=0,
            client=httpx.Client(transport=httpx.MockTransport(failing_handler)),
        )
    )
    registry.register(_youth4work(youth4work_handler))

    payload = execute_search_jobs(
        query="Data Analyst", location="Bangalore", country="in", registry=registry
    )

    assert payload["ok"] is True
    assert payload["deduplicated_count"] == 1
    by_provider = {src["provider"]: src for src in payload["sources"]}
    assert by_provider["adzuna"]["errors"]
    assert by_provider["adzuna"]["records_retrieved"] == 0
    assert by_provider["youth4work"]["errors"] == []
    assert by_provider["youth4work"]["records_retrieved"] == 1


def test_registry_reports_unconfigured_adzuna_without_crashing_others() -> None:
    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "y-1",
                        "title": "Data Analyst",
                        "company": "Acme Analytics",
                        "city": "Bangalore",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(AdzunaProvider(app_id="", app_key="", default_country="us"))
    registry.register(_youth4work(youth4work_handler))

    payload = execute_search_jobs(
        query="Data Analyst", location="Bangalore", country="in", registry=registry
    )

    assert payload["ok"] is True
    assert payload["deduplicated_count"] == 1
    by_provider = {src["provider"]: src for src in payload["sources"]}
    assert "not configured" in by_provider["adzuna"]["errors"][0]
    assert by_provider["youth4work"]["records_retrieved"] == 1


def test_registry_reports_coverage_limitation_for_unsupported_market() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 0, "results": []})

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(
        AdzunaProvider(
            app_id="test-app-id",
            app_key="test-app-key",
            max_retries=0,
            client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
    )
    registry.register(
        Youth4workProvider(
            max_retries=0, client=httpx.Client(transport=httpx.MockTransport(handler))
        )
    )

    payload = execute_search_jobs(query="Data Analyst", location="Tokyo", country="jp", registry=registry)

    assert payload["ok"] is False
    assert payload["deduplicated_count"] == 0
    assert {src["provider"] for src in payload["sources"]} == {"adzuna", "youth4work"}
    assert all(src["coverage_limited"] for src in payload["sources"])
    assert all(src["errors"] for src in payload["sources"])
