"""Provider-independent jobs integration package."""

from app.providers.base import (
    AggregatedSearchResult,
    JobProvider,
    ProviderError,
    ProviderSearchMetadata,
    ProviderSearchQuery,
    ProviderSearchResult,
    deduplicate_postings,
    infer_country_from_location,
    is_posting_geographically_relevant,
    resolve_target_country,
)
from app.providers.adzuna import ADZUNA_COUNTRY_CODES, AdzunaProvider
from app.providers.registry import ProviderRegistry, get_default_registry
from app.providers.youth4work import Youth4workProvider

__all__ = [
    "ADZUNA_COUNTRY_CODES",
    "AdzunaProvider",
    "AggregatedSearchResult",
    "JobProvider",
    "ProviderError",
    "ProviderRegistry",
    "ProviderSearchMetadata",
    "ProviderSearchQuery",
    "ProviderSearchResult",
    "Youth4workProvider",
    "deduplicate_postings",
    "get_default_registry",
    "infer_country_from_location",
    "is_posting_geographically_relevant",
    "resolve_target_country",
]
