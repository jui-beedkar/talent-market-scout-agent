"""Provider-independent job search abstractions and conservative deduplication."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

from pydantic import BaseModel, Field

from app.schemas import JobPosting, SourceAttribution

_PUNCT_SPACE_RE = re.compile(r"[^a-z0-9]+")

_INDIA_LOCATION_RE = re.compile(
    r"\b("
    r"india|bangalore|bengaluru|mumbai|delhi|new delhi|ncr|hyderabad|pune|"
    r"chennai|kolkata|calcutta|noida|gurugram|gurgaon|ahmedabad|jaipur|"
    r"kochi|cochin|indore|chandigarh|bhubaneswar|lucknow|surat|nagpur|"
    r"karnataka|maharashtra|tamil nadu|telangana|uttar pradesh|west bengal|"
    r"haryana|kerala|gujarat|rajasthan"
    r")\b",
    re.IGNORECASE,
)

_US_LOCATION_RE = re.compile(
    r"\b("
    r"usa|u\.s\.a?\.|united states|texas|austin|dallas|houston|san antonio|"
    r"fort worth|california|san francisco|los angeles|san diego|san jose|"
    r"new york|nyc|seattle|chicago|boston|atlanta|denver|miami|phoenix|"
    r"florida|illinois|washington|massachusetts|georgia|colorado|arizona"
    r")\b|(?:,\s*(?:tx|ca|ny|wa|ma|il|fl|ga|co|az|nc|va|pa|oh)\b)",
    re.IGNORECASE,
)

_UK_LOCATION_RE = re.compile(
    r"\b(uk|u\.k\.|united kingdom|england|scotland|wales|london|manchester|birmingham|edinburgh|bristol)\b",
    re.IGNORECASE,
)

_OTHER_COUNTRY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ca", re.compile(r"\b(canada|toronto|vancouver|montreal|ottawa|calgary)\b", re.IGNORECASE)),
    ("au", re.compile(r"\b(australia|sydney|melbourne|brisbane|perth)\b", re.IGNORECASE)),
    ("sg", re.compile(r"\b(singapore)\b", re.IGNORECASE)),
    ("de", re.compile(r"\b(germany|berlin|munich|frankfurt|hamburg)\b", re.IGNORECASE)),
)


def infer_country_from_location(location: str | None) -> str | None:
    """Infer a 2-letter ISO country code from explicit city/state/country cues."""
    if not location or not location.strip():
        return None
    text = location.strip()
    if _INDIA_LOCATION_RE.search(text):
        return "in"
    if _US_LOCATION_RE.search(text):
        return "us"
    if _UK_LOCATION_RE.search(text):
        return "gb"
    for code, pattern in _OTHER_COUNTRY_PATTERNS:
        if pattern.search(text):
            return code
    return None


def resolve_target_country(country: str | None, *locations: str | None) -> str | None:
    """Single authoritative country-resolution path shared by graph and registry.

    An explicit 2-letter ``country`` hint always wins (user-supplied country is
    never overridden). Otherwise the first location that yields a recognized
    country cue is used. Returns ``None`` when the market cannot be resolved, so
    callers never silently assume a default country (e.g. US for "Remote").
    """
    if country and country.strip():
        cleaned = country.strip().lower()
        if len(cleaned) == 2:
            return cleaned
    for location in locations:
        inferred = infer_country_from_location(location)
        if inferred:
            return inferred
    return None


def is_posting_geographically_relevant(
    posting: JobPosting,
    target_country: str | None,
) -> bool:
    """Return False when a posting clearly belongs to a different country than requested."""
    if not target_country:
        return True
    target = target_country.strip().lower()
    inferred_loc_country = infer_country_from_location(posting.location)
    if inferred_loc_country is not None:
        return inferred_loc_country == target
    if posting.country_code and posting.country_code.strip():
        return posting.country_code.strip().lower() == target
    return True


class ProviderError(RuntimeError):
    """Raised when a job provider fails to fetch or parse postings."""

    def __init__(
        self,
        provider: str,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


class ProviderSearchQuery(BaseModel):
    """Normalized query passed to any registered JobProvider."""

    query: str = Field(min_length=1, description="Role title or search keywords.")
    location: str | None = Field(default=None, description="City or region filter.")
    country: str | None = Field(default=None, description="Optional country/market hint.")
    page: int = Field(default=1, ge=1, description="1-based starting page index.")
    limit: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional cap on retrieved records; triggers pagination when set.",
    )


class ProviderSearchMetadata(BaseModel):
    """Source-level pagination and retrieval metadata returned separately from records."""

    provider: str = Field(min_length=1)
    page: int = Field(ge=1)
    page_size: int | None = Field(default=None, ge=0)
    has_more: bool = False
    reported_total: int | None = Field(
        default=None,
        ge=0,
        description="Total reported by the provider API, distinct from records_retrieved.",
    )
    records_retrieved: int = Field(default=0, ge=0)
    pages_fetched: int = Field(default=0, ge=0)
    browse_all: str | None = None
    coverage_limited: bool = False
    errors: list[str] = Field(default_factory=list)


class ProviderSearchResult(BaseModel):
    """Normalized postings and source metadata from a single provider search."""

    postings: list[JobPosting] = Field(default_factory=list)
    metadata: ProviderSearchMetadata


class AggregatedSearchResult(BaseModel):
    """Combined, optionally deduplicated search output across one or more providers."""

    postings: list[JobPosting] = Field(default_factory=list)
    raw_count: int = Field(default=0, ge=0)
    deduplicated_count: int = Field(default=0, ge=0)
    duplicates_removed: int = Field(default=0, ge=0)
    sources: list[ProviderSearchMetadata] = Field(default_factory=list)


class JobProvider(ABC):
    """Abstract interface that every job-board provider adapter must implement."""

    name: str
    supported_countries: frozenset[str] | None = None

    def supports_country(self, country_code: str | None) -> bool:
        """Return True when the provider covers the requested 2-letter country code."""
        if self.supported_countries is None or not country_code:
            return True
        return country_code.strip().lower() in self.supported_countries

    @abstractmethod
    def search(self, query: ProviderSearchQuery) -> ProviderSearchResult:
        """Execute a search against the provider and return normalized JobPosting records."""


def _normalize_text(value: str | None) -> str:
    """Lowercase and collapse non-alphanumeric characters for conservative matching."""
    if not value:
        return ""
    return _PUNCT_SPACE_RE.sub(" ", value.lower()).strip()


def _ensure_initial_attribution(posting: JobPosting) -> JobPosting:
    """Ensure the posting carries at least its own primary SourceAttribution."""
    if posting.source_attributions:
        return posting.model_copy(deep=True)
    copy = posting.model_copy(deep=True)
    copy.source_attributions = [
        SourceAttribution(
            source=copy.source,
            provider_job_id=copy.provider_job_id,
            url=copy.url,
        )
    ]
    return copy


def _merge_posting(canonical: JobPosting, duplicate: JobPosting) -> None:
    """Merge provenance (and strictly missing non-salary metadata) from a duplicate."""
    existing_keys = {
        (attr.source.lower(), attr.provider_job_id or "", attr.url or "")
        for attr in canonical.source_attributions
    }
    incoming_attrs = duplicate.source_attributions or [
        SourceAttribution(
            source=duplicate.source,
            provider_job_id=duplicate.provider_job_id,
            url=duplicate.url,
        )
    ]
    for attr in incoming_attrs:
        key = (attr.source.lower(), attr.provider_job_id or "", attr.url or "")
        if key not in existing_keys:
            canonical.source_attributions.append(attr)
            existing_keys.add(key)

    if duplicate.skills:
        seen_skills = {s.lower() for s in canonical.skills}
        for skill in duplicate.skills:
            if skill.lower() not in seen_skills:
                canonical.skills.append(skill)
                seen_skills.add(skill.lower())

    if not canonical.description and duplicate.description:
        canonical.description = duplicate.description
    if canonical.experience_years is None and duplicate.experience_years is not None:
        canonical.experience_years = duplicate.experience_years
    if canonical.created_at is None and duplicate.created_at is not None:
        canonical.created_at = duplicate.created_at
    if canonical.url is None and duplicate.url is not None:
        canonical.url = duplicate.url


def deduplicate_postings(postings: list[JobPosting]) -> tuple[list[JobPosting], int]:
    """Deduplicate postings by (provider, provider_job_id) and conservative cross-provider key.

    Cross-provider deduplication requires both normalized title and normalized employer
    to be non-empty (plus normalized location), so unrelated postings with matching titles
    but missing or different employers are never collapsed.
    """
    unique: list[JobPosting] = []
    by_provider_id: dict[tuple[str, str], JobPosting] = {}
    by_fingerprint: dict[tuple[str, str, str], JobPosting] = {}
    duplicates_removed = 0

    for raw_posting in postings:
        posting = _ensure_initial_attribution(raw_posting)

        provider_key: tuple[str, str] | None = None
        if posting.provider_job_id:
            provider_key = (posting.source.strip().lower(), posting.provider_job_id.strip())

        norm_title = _normalize_text(posting.title)
        norm_company = _normalize_text(posting.company)
        norm_location = _normalize_text(posting.location)
        fingerprint_key: tuple[str, str, str] | None = (
            (norm_title, norm_company, norm_location)
            if norm_title and norm_company
            else None
        )

        match: JobPosting | None = None
        if provider_key and provider_key in by_provider_id:
            match = by_provider_id[provider_key]
        elif fingerprint_key and fingerprint_key in by_fingerprint:
            match = by_fingerprint[fingerprint_key]

        if match is not None:
            _merge_posting(match, posting)
            duplicates_removed += 1
            continue

        unique.append(posting)
        if provider_key:
            by_provider_id[provider_key] = posting
        if fingerprint_key:
            by_fingerprint[fingerprint_key] = posting

    return unique, duplicates_removed
