"""Youth4work public jobs API adapter."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings
from app.providers.base import (
    JobProvider,
    ProviderError,
    ProviderSearchMetadata,
    ProviderSearchQuery,
    ProviderSearchResult,
)
from app.schemas import JobPosting, SalaryPeriod, SourceAttribution

logger = logging.getLogger(__name__)

_RECORD_LIST_KEYS = ("jobs", "results", "data", "items")
_TOTAL_KEYS = ("total", "totalCount", "total_count", "count")
_VALID_SALARY_PERIODS: set[str] = {"annual", "monthly", "hourly", "daily", "unknown"}


def _is_retryable_provider_error(exc: BaseException) -> bool:
    return isinstance(exc, ProviderError) and exc.retryable


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _first_present(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _parse_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _parse_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= 0 else None


def _parse_skills(value: Any) -> list[str]:
    raw_items: list[str] = []
    if isinstance(value, list):
        raw_items = [str(item).strip() for item in value if item is not None]
    elif isinstance(value, str):
        raw_items = [part.strip() for part in value.split(",")]

    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_items:
        if item and item.lower() not in seen:
            seen.add(item.lower())
            cleaned.append(item)
    return cleaned


def _parse_strict_datetime(raw_value: str | None) -> datetime | None:
    """Parse strict ISO-8601/YYYY-MM-DD dates; return None for relative strings."""
    if not raw_value:
        return None
    candidate = raw_value.strip()
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _parse_salary_period(value: Any) -> SalaryPeriod:
    cleaned = _clean_str(value)
    if cleaned and cleaned.lower() in _VALID_SALARY_PERIODS:
        return cleaned.lower()  # type: ignore[return-value]
    return "unknown"


class Youth4workProvider(JobProvider):
    """Adapter for the Youth4work public search_jobs endpoint (India-focused)."""

    name = "youth4work"
    supported_countries: frozenset[str] | None = frozenset({"in"})

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        max_pages: int = 10,
        retry_wait_seconds: float = 0.25,
        client: httpx.Client | None = None,
    ) -> None:
        settings: Settings = get_settings()
        self.base_url = base_url or settings.youth4work_base_url
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.job_provider_timeout_seconds
        )
        self.max_retries = (
            max_retries if max_retries is not None else settings.job_provider_max_retries
        )
        self.max_pages = max(1, max_pages)
        self.retry_wait_seconds = max(0.0, retry_wait_seconds)
        self._client = client

    def _request_page(
        self,
        client: httpx.Client,
        *,
        query_text: str,
        city: str | None,
        page: int,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"query": query_text, "page": page}
        if city and city.strip():
            payload["city"] = city.strip()

        @retry(
            reraise=True,
            stop=stop_after_attempt(self.max_retries + 1),
            wait=wait_exponential(
                multiplier=self.retry_wait_seconds,
                min=self.retry_wait_seconds,
                max=max(self.retry_wait_seconds, 2.0),
            ),
            retry=retry_if_exception(_is_retryable_provider_error),
        )
        def _send() -> dict[str, Any]:
            try:
                response = client.post(self.base_url, json=payload)
            except httpx.TimeoutException as exc:
                raise ProviderError(
                    self.name,
                    f"Request timed out after {self.timeout_seconds}s: {exc}",
                    retryable=True,
                ) from exc
            except httpx.RequestError as exc:
                raise ProviderError(
                    self.name,
                    f"Network error calling Youth4work API: {exc}",
                    retryable=True,
                ) from exc

            if response.status_code >= 400:
                retryable = response.status_code == 429 or response.status_code >= 500
                raise ProviderError(
                    self.name,
                    f"HTTP {response.status_code} from Youth4work API.",
                    status_code=response.status_code,
                    retryable=retryable,
                )

            try:
                data = response.json()
            except ValueError as exc:
                raise ProviderError(
                    self.name,
                    f"Invalid JSON response from Youth4work API: {exc}",
                    status_code=response.status_code,
                    retryable=False,
                ) from exc

            if not isinstance(data, dict):
                raise ProviderError(
                    self.name,
                    f"Expected JSON object from Youth4work API, got {type(data).__name__}.",
                    status_code=response.status_code,
                    retryable=False,
                )
            return data

        return _send()

    def _extract_records(self, data: dict[str, Any]) -> list[Any]:
        for key in _RECORD_LIST_KEYS:
            if key in data:
                records = data[key]
                if records is None:
                    # A recognized list key explicitly set to null means zero listings.
                    return []
                if not isinstance(records, list):
                    raise ProviderError(
                        self.name,
                        f"Expected list under '{key}' in Youth4work response, got {type(records).__name__}.",
                    )
                return records
        # No recognized list key at all: the response reports zero listings, which is a
        # valid successful (empty) search rather than a provider failure.
        return []

    def _normalize_record(self, raw: Any, country: str | None) -> JobPosting | None:
        if not isinstance(raw, dict):
            logger.warning("Skipping malformed Youth4work record of type %s", type(raw).__name__)
            return None

        title = _clean_str(raw.get("title"))
        if not title:
            logger.warning("Skipping Youth4work record with missing title: %r", raw.get("id"))
            return None

        provider_job_id = _clean_str(raw.get("id"))
        company = _clean_str(raw.get("company"))
        city = _clean_str(raw.get("city")) or _clean_str(raw.get("location"))
        url = _clean_str(raw.get("url"))
        posted_raw = _clean_str(raw.get("posted"))
        created_at = _parse_strict_datetime(posted_raw)
        contract_type = _clean_str(raw.get("type"))
        experience_years = _clean_str(raw.get("experienceYears"))
        skills = _parse_skills(raw.get("skills"))
        gov_raw = raw.get("government")
        is_government = gov_raw if isinstance(gov_raw, bool) else None

        # Only populate salary fields if explicitly present in the payload.
        salary_min = _parse_float(_first_present(raw, "salaryMin", "salary_min"))
        salary_max = _parse_float(_first_present(raw, "salaryMax", "salary_max"))
        if salary_min is not None and salary_max is not None and salary_max < salary_min:
            salary_min, salary_max = None, None
        salary_currency = _clean_str(
            _first_present(raw, "salaryCurrency", "salary_currency")
        )
        if salary_currency and len(salary_currency) != 3:
            salary_currency = None
        salary_period = _parse_salary_period(
            _first_present(raw, "salaryPeriod", "salary_period")
        )
        predicted_raw = _first_present(raw, "salaryIsPredicted", "salary_is_predicted")
        salary_is_predicted = predicted_raw if isinstance(predicted_raw, bool) else None

        if provider_job_id:
            posting_id = f"{self.name}:{provider_job_id}"
        else:
            digest_input = f"{title}|{company or ''}|{city or ''}|{url or ''}"
            digest = hashlib.sha1(digest_input.encode("utf-8")).hexdigest()[:12]
            posting_id = f"{self.name}:anon:{digest}"

        return JobPosting(
            posting_id=posting_id,
            source=self.name,
            provider_job_id=provider_job_id,
            title=title,
            company=company,
            location=city,
            country_code=country.strip().lower() if country and len(country.strip()) == 2 else None,
            created_at=created_at,
            posted_raw=posted_raw,
            url=url,
            description=_clean_str(raw.get("description")) or "",
            contract_type=contract_type,
            experience_years=experience_years,
            skills=skills,
            is_government=is_government,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=salary_currency,
            salary_period=salary_period,
            salary_is_predicted=salary_is_predicted,
            source_attributions=[
                SourceAttribution(
                    source=self.name,
                    provider_job_id=provider_job_id,
                    url=url,
                )
            ],
        )

    def search(self, query: ProviderSearchQuery) -> ProviderSearchResult:
        """Fetch and normalize one or more pages from Youth4work without over-fetching."""
        collected: list[JobPosting] = []
        current_page = query.page
        pages_fetched = 0
        last_page_size: int | None = None
        last_has_more = False
        reported_total: int | None = None
        browse_all: str | None = None

        def _run_with_client(client: httpx.Client) -> None:
            nonlocal current_page, pages_fetched, last_page_size, last_has_more, reported_total, browse_all

            while True:
                data = self._request_page(
                    client,
                    query_text=query.query,
                    city=query.location,
                    page=current_page,
                )
                pages_fetched += 1

                records = self._extract_records(data)
                last_page_size = _parse_int(data.get("pageSize"))
                last_has_more = bool(data.get("hasMore", False))
                browse_all = _clean_str(data.get("browseAll")) or browse_all

                for total_key in _TOTAL_KEYS:
                    parsed_total = _parse_int(data.get(total_key))
                    if parsed_total is not None:
                        reported_total = parsed_total
                        break

                page_postings: list[JobPosting] = []
                for raw in records:
                    normalized = self._normalize_record(raw, query.country)
                    if normalized is not None:
                        page_postings.append(normalized)

                collected.extend(page_postings)

                # Stop immediately on single-page queries, when hasMore is False,
                # when a page yields no valid records, or when the requested limit is reached.
                if (
                    query.limit is None
                    or not last_has_more
                    or not records
                    or len(collected) >= query.limit
                    or pages_fetched >= self.max_pages
                ):
                    break

                current_page += 1

        if self._client is not None:
            _run_with_client(self._client)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                _run_with_client(client)

        if query.limit is not None and len(collected) > query.limit:
            collected = collected[: query.limit]

        metadata = ProviderSearchMetadata(
            provider=self.name,
            page=query.page,
            page_size=last_page_size,
            has_more=last_has_more,
            reported_total=reported_total,
            records_retrieved=len(collected),
            pages_fetched=pages_fetched,
            browse_all=browse_all,
        )
        return ProviderSearchResult(postings=collected, metadata=metadata)
