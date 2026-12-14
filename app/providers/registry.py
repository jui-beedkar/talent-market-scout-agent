"""Provider registry enabling multi-provider job search without coupling downstream logic."""

from __future__ import annotations

import logging

from app.config import Settings, get_settings
from app.providers.base import (
    AggregatedSearchResult,
    JobProvider,
    ProviderError,
    ProviderSearchMetadata,
    ProviderSearchQuery,
    deduplicate_postings,
    is_posting_geographically_relevant,
    resolve_target_country,
)
from app.providers.adzuna import AdzunaProvider
from app.providers.youth4work import Youth4workProvider
from app.schemas import JobPosting

logger = logging.getLogger(__name__)


class ProviderRegistry:
    """Registry of named JobProvider adapters."""

    def __init__(self, default_provider: str = "youth4work") -> None:
        self._providers: dict[str, JobProvider] = {}
        self.default_provider = default_provider.strip().lower()

    def register(self, provider: JobProvider) -> None:
        """Register a provider instance under its normalized lowercase name."""
        key = provider.name.strip().lower()
        if not key:
            raise ValueError("Provider name cannot be empty.")
        self._providers[key] = provider

    def get(self, name: str) -> JobProvider:
        """Retrieve a registered provider or raise ValueError with available names."""
        key = name.strip().lower()
        if key not in self._providers:
            available = ", ".join(sorted(self._providers)) or "<none>"
            raise ValueError(f"Unknown job provider '{name}'. Available: {available}")
        return self._providers[key]

    def list_providers(self) -> list[str]:
        """Return sorted names of all registered providers."""
        return sorted(self._providers)

    def resolve_providers(self, selection: str | list[str] | None) -> list[str]:
        """Resolve provider selection to concrete provider names.

        ``None`` (no explicit preference) fans out to every registered provider; coverage
        and credential checks then run per provider. ``"default"``/empty selects the
        configured default provider only, and ``"all"`` selects every registered provider.
        """
        if selection is None:
            return self.list_providers()
        if isinstance(selection, str):
            cleaned = selection.strip().lower()
            if not cleaned or cleaned == "default":
                return [self.default_provider]
            if cleaned == "all":
                return self.list_providers()
            names = [part.strip().lower() for part in cleaned.split(",") if part.strip()]
            return names or [self.default_provider]
        names = [part.strip().lower() for part in selection if part.strip()]
        return names or [self.default_provider]

    @staticmethod
    def _coverage_limitation(
        provider_name: str,
        provider: JobProvider,
        target_country: str | None,
        location: str | None,
    ) -> str | None:
        """Return a coverage-limitation message when a provider must not be searched.

        ``None`` means the provider is eligible. A provider is ineligible either when
        it does not cover the resolved market, or when the market could not be resolved
        and the provider is country-scoped (``supported_countries`` is not ``None``):
        an unresolved market is never turned into an unrestricted search.
        """
        if target_country:
            if provider.supports_country(target_country):
                return None
            supported_label = ", ".join(
                sorted(code.upper() for code in (provider.supported_countries or ()))
            )
            return (
                f"Provider coverage limitation: '{provider_name}' covers {supported_label} only "
                f"and does not support requested market '{target_country.upper()}' "
                f"(location='{location or 'unspecified'}')."
            )
        if provider.supported_countries is not None:
            return (
                f"Provider coverage limitation: '{provider_name}' requires a specific country/market "
                f"but the requested market could not be resolved from "
                f"(location='{location or 'unspecified'}'); no unrestricted search was sent."
            )
        return None

    def search(
        self,
        query: ProviderSearchQuery,
        *,
        providers: str | list[str] | None = None,
        deduplicate: bool = True,
    ) -> AggregatedSearchResult:
        """Execute a search across selected providers and return normalized, deduplicated results.

        The market country is resolved once via ``resolve_target_country`` (the single
        authoritative resolver shared with the graph). Providers that do not cover the
        resolved market — or that require a country which could not be resolved — are
        reported as coverage limitations instead of being searched.
        """
        selected = self.resolve_providers(providers)
        target_country = resolve_target_country(query.country, query.location)
        all_postings: list[JobPosting] = []
        sources: list[ProviderSearchMetadata] = []

        for provider_name in selected:
            provider = self.get(provider_name)
            limitation = self._coverage_limitation(
                provider_name, provider, target_country, query.location
            )
            if limitation is not None:
                logger.info(limitation)
                sources.append(
                    ProviderSearchMetadata(
                        provider=provider_name,
                        page=query.page,
                        has_more=False,
                        records_retrieved=0,
                        pages_fetched=0,
                        coverage_limited=True,
                        errors=[limitation],
                    )
                )
                continue

            try:
                result = provider.search(query)
                relevant: list[JobPosting] = []
                rejected_count = 0
                for posting in result.postings:
                    if is_posting_geographically_relevant(posting, target_country):
                        relevant.append(posting)
                    else:
                        rejected_count += 1

                if rejected_count:
                    filter_msg = (
                        f"Filtered out {rejected_count} geographically irrelevant posting(s) "
                        f"that did not match target market '{(target_country or '').upper()}'."
                    )
                    result.metadata.errors.append(filter_msg)
                    result.metadata.records_retrieved = len(relevant)
                    if not relevant:
                        result.metadata.coverage_limited = True

                all_postings.extend(relevant)
                sources.append(result.metadata)
            except ProviderError as exc:
                logger.warning("Provider '%s' search failed: %s", provider_name, exc.message)
                sources.append(
                    ProviderSearchMetadata(
                        provider=provider_name,
                        page=query.page,
                        records_retrieved=0,
                        pages_fetched=0,
                        errors=[exc.message],
                    )
                )

        raw_count = len(all_postings)
        if deduplicate:
            final_postings, duplicates_removed = deduplicate_postings(all_postings)
        else:
            final_postings, duplicates_removed = all_postings, 0

        return AggregatedSearchResult(
            postings=final_postings,
            raw_count=raw_count,
            deduplicated_count=len(final_postings),
            duplicates_removed=duplicates_removed,
            sources=sources,
        )


def get_default_registry(settings: Settings | None = None) -> ProviderRegistry:
    """Build a registry preloaded with verified job providers."""
    resolved_settings = settings or get_settings()
    registry = ProviderRegistry(default_provider=resolved_settings.default_job_provider)
    registry.register(
        Youth4workProvider(
            base_url=resolved_settings.youth4work_base_url,
            timeout_seconds=resolved_settings.job_provider_timeout_seconds,
            max_retries=resolved_settings.job_provider_max_retries,
        )
    )
    # Adzuna is always registered; when credentials are absent its search reports a
    # "not configured" error while other eligible providers continue to run.
    registry.register(
        AdzunaProvider(
            timeout_seconds=resolved_settings.adzuna_timeout_seconds,
            max_retries=resolved_settings.adzuna_max_retries,
        )
    )
    return registry
