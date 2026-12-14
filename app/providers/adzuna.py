"""Adzuna public jobs API adapter (international job market coverage)."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from pydantic import SecretStr
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings
from app.providers.base import (
    JobProvider,
    ProviderError,
    ProviderSearchMetadata,
    ProviderSearchQuery,
    ProviderSearchResult,
    resolve_target_country,
)
from app.schemas import JobPosting, SalaryPeriod, SourceAttribution

logger = logging.getLogger(__name__)

_DEFAULT_BASE_URL = "https://api.adzuna.com/v1/api/jobs"

# Adzuna exposes one search endpoint per country; the path segment is the lowercase
# 2-letter country code. Only markets listed here are considered supported.
ADZUNA_COUNTRY_CODES: frozenset[str] = frozenset(
    {
        "at",
        "au",
        "be",
        "br",
        "ca",
        "ch",
        "de",
        "es",
        "fr",
        "gb",
        "in",
        "it",
        "mx",
        "nl",
        "nz",
        "pl",
        "sg",
        "us",
        "za",
    }
)

# Adzuna caps `results_per_page` at 50; larger values are rejected by the API.
MAX_RESULTS_PER_PAGE = 50

# Adzuna does not return a currency or pay-period field, so those stay unset and
# the period remains "unknown" rather than being inferred.
_VALID_SALARY_PERIODS: set[str] = {"annual", "monthly", "hourly", "daily", "unknown"}


def _is_retryable_provider_error(exc: BaseException) -> bool:
    return isinstance(exc, ProviderError) and exc.retryable


def _resolve_secret(explicit: str | None, secret: SecretStr | None) -> str:
    """Resolve a credential from an explicit argument or configured settings."""
    if explicit is not None:
        return explicit.strip()
    if secret is None:
        return ""
    raw = secret.get_secret_value().strip()
    return "" if raw.lower().startswith("your_") else raw


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _nested(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key)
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


def _parse_bool_flag(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in {"1", "true", "yes"}:
            return True
        if cleaned in {"0", "false", "no"}:
            return False
    return None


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


class AdzunaProvider(JobProvider):
    """Adapter for the Adzuna job search API (country-specific endpoints)."""

    name = "adzuna"
    supported_countries: frozenset[str] = ADZUNA_COUNTRY_CODES

    def __init__(
        self,
        *,
        app_id: str | None = None,
        app_key: str | None = None,
        base_url: str | None = None,
        default_country: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        max_pages: int = 5,
        retry_wait_seconds: float = 0.25,
        client: httpx.Client | None = None,
    ) -> None:
        settings: Settings = get_settings()
        self.base_url = (base_url or _DEFAULT_BASE_URL).rstrip("/")
        self._app_id = _resolve_secret(app_id, settings.adzuna_app_id)
        self._app_key = _resolve_secret(app_key, settings.adzuna_app_key)
        self.default_country = (default_country or settings.adzuna_default_country).strip().lower()
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else settings.adzuna_timeout_seconds
        )
        self.max_retries = (
            max_retries if max_retries is not None else settings.adzuna_max_retries
        )
        self.max_pages = max(1, max_pages)
        self.retry_wait_seconds = max(0.0, retry_wait_seconds)
        self._client = client

    @property
    def is_configured(self) -> bool:
        """Return True when both Adzuna credentials are present."""
        return bool(self._app_id and self._app_key)

    def _resolve_country(self, query: ProviderSearchQuery) -> str | None:
        resolved = resolve_target_country(query.country, query.location)
        if resolved:
            return resolved
        fallback = self.default_country.strip().lower()
        return fallback if len(fallback) == 2 else None

    def _results_per_page(self, limit: int | None) -> int:
        if limit is None:
            return MAX_RESULTS_PER_PAGE
        return max(1, min(limit, MAX_RESULTS_PER_PAGE))

    def _request_page(
        self,
        client: httpx.Client,
        *,
        country: str,
        query_text: str,
        location: str | None,
        page: int,
        results_per_page: int,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{country}/search/{page}"
        params: dict[str, Any] = {
            "app_id": self._app_id,
            "app_key": self._app_key,
            "results_per_page": results_per_page,
            "content-type": "application/json",
        }
        if query_text and query_text.strip():
            params["what"] = query_text.strip()
        if location and location.strip():
            params["where"] = location.strip()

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
                response = client.get(url, params=params)
            except httpx.TimeoutException as exc:
                raise ProviderError(
                    self.name,
                    f"Request timed out after {self.timeout_seconds}s: {exc}",
                    retryable=True,
                ) from exc
            except httpx.RequestError as exc:
                raise ProviderError(
                    self.name,
                    f"Network error calling Adzuna API: {exc}",
                    retryable=True,
                ) from exc

            if response.status_code >= 400:
                retryable = response.status_code == 429 or response.status_code >= 500
                raise ProviderError(
                    self.name,
                    f"HTTP {response.status_code} from Adzuna API.",
                    status_code=response.status_code,
                    retryable=retryable,
                )

            try:
                data = response.json()
            except ValueError as exc:
                raise ProviderError(
                    self.name,
                    "Adzuna API returned invalid JSON.",
                    status_code=response.status_code,
                    retryable=False,
                ) from exc

            if not isinstance(data, dict):
                raise ProviderError(
                    self.name,
                    f"Expected JSON object from Adzuna API, got {type(data).__name__}.",
                    status_code=response.status_code,
                    retryable=False,
                )
            return data

        return _send()

    def _extract_results(self, data: dict[str, Any]) -> list[Any]:
        if "results" not in data:
            raise ProviderError(
                self.name,
                "Unexpected Adzuna response shape: no 'results' list found.",
                retryable=False,
            )
        records = data["results"]
        if records is None:
            return []
        if not isinstance(records, list):
            raise ProviderError(
                self.name,
                f"Expected list under 'results' in Adzuna response, got {type(records).__name__}.",
                retryable=False,
            )
        return records

    def _normalize_record(self, raw: Any, country: str) -> JobPosting | None:
        if not isinstance(raw, dict):
            logger.warning("Skipping malformed Adzuna record of type %s", type(raw).__name__)
            return None

        title = _clean_str(raw.get("title"))
        if not title:
            logger.warning("Skipping Adzuna record with missing title: %r", raw.get("id"))
            return None

        provider_job_id = _clean_str(raw.get("id"))
        company = _clean_str(_nested(raw.get("company"), "display_name"))
        location = _clean_str(_nested(raw.get("location"), "display_name"))
        category = _clean_str(_nested(raw.get("category"), "label"))
        url = _clean_str(raw.get("redirect_url"))
        posted_raw = _clean_str(raw.get("created"))
        created_at = _parse_strict_datetime(posted_raw)
        contract_type = _clean_str(raw.get("contract_type"))
        contract_time = _clean_str(raw.get("contract_time"))

        # Only populate salary numbers when the API supplies them; Adzuna does not
        # return a currency or pay period, so those must stay unknown/unset.
        salary_min = _parse_float(raw.get("salary_min"))
        salary_max = _parse_float(raw.get("salary_max"))
        if salary_min is not None and salary_max is not None and salary_max < salary_min:
            salary_min, salary_max = None, None
        salary_currency = _clean_str(raw.get("salary_currency"))
        if salary_currency and len(salary_currency) != 3:
            salary_currency = None
        salary_period = _parse_salary_period(raw.get("salary_period"))
        salary_is_predicted = _parse_bool_flag(raw.get("salary_is_predicted"))

        if provider_job_id:
            posting_id = f"{self.name}:{provider_job_id}"
        else:
            digest_input = f"{title}|{company or ''}|{location or ''}|{url or ''}"
            digest = hashlib.sha1(digest_input.encode("utf-8")).hexdigest()[:12]
            posting_id = f"{self.name}:anon:{digest}"

        return JobPosting(
            posting_id=posting_id,
            source=self.name,
            provider_job_id=provider_job_id,
            title=title,
            company=company,
            location=location,
            country_code=country,
            created_at=created_at,
            posted_raw=posted_raw,
            url=url,
            description=_clean_str(raw.get("description")) or "",
            category=category,
            contract_type=contract_type,
            contract_time=contract_time,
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
        """Fetch and normalize one or more Adzuna pages without over-fetching."""
        if not self.is_configured:
            raise ProviderError(
                self.name,
                "Adzuna provider is not configured: set ADZUNA_APP_ID and ADZUNA_APP_KEY.",
                retryable=False,
            )

        country = self._resolve_country(query)
        if country is None:
            raise ProviderError(
                self.name,
                "Adzuna search requires a 2-letter country code; none could be resolved "
                "from the request or ADZUNA_DEFAULT_COUNTRY.",
                retryable=False,
            )
        if not self.supports_country(country):
            supported = ", ".join(sorted(code.upper() for code in self.supported_countries))
            raise ProviderError(
                self.name,
                f"Provider coverage limitation: 'adzuna' covers {supported} only and does not "
                f"support requested market '{country.upper()}'.",
                retryable=False,
            )

        results_per_page = self._results_per_page(query.limit)
        collected: list[JobPosting] = []
        current_page = query.page
        pages_fetched = 0
        reported_total: int | None = None
        exhausted = False

        def _run_with_client(client: httpx.Client) -> None:
            nonlocal current_page, pages_fetched, reported_total, exhausted

            while True:
                data = self._request_page(
                    client,
                    country=country,
                    query_text=query.query,
                    location=query.location,
                    page=current_page,
                    results_per_page=results_per_page,
                )
                pages_fetched += 1

                if reported_total is None:
                    reported_total = _parse_int(data.get("count"))

                records = self._extract_results(data)
                for raw in records:
                    normalized = self._normalize_record(raw, country)
                    if normalized is not None:
                        collected.append(normalized)

                reached_limit = query.limit is not None and len(collected) >= query.limit
                at_end = (
                    reported_total is not None and current_page * results_per_page >= reported_total
                )
                if not records or reached_limit or at_end or pages_fetched >= self.max_pages:
                    exhausted = not records
                    break

                current_page += 1

        if self._client is not None:
            _run_with_client(self._client)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                _run_with_client(client)

        if query.limit is not None and len(collected) > query.limit:
            collected = collected[: query.limit]

        has_more = False
        if not exhausted:
            if query.limit is not None and len(collected) >= query.limit:
                has_more = True
            elif reported_total is not None:
                has_more = current_page * results_per_page < reported_total

        metadata = ProviderSearchMetadata(
            provider=self.name,
            page=query.page,
            page_size=results_per_page,
            has_more=has_more,
            reported_total=reported_total,
            records_retrieved=len(collected),
            pages_fetched=pages_fetched,
        )
        return ProviderSearchResult(postings=collected, metadata=metadata)
