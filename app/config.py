"""Application configuration loaded safely from environment variables."""

from __future__ import annotations

import logging
from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _is_missing_or_placeholder(secret: SecretStr | None) -> bool:
    """Return True when a secret is unset, blank, or an example placeholder."""
    if secret is None:
        return True
    raw = secret.get_secret_value().strip()
    return not raw or raw.lower().startswith("your_")


class Settings(BaseSettings):
    """Runtime settings for Joveo Talent Market Scout."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Gemini LLM configuration
    gemini_api_key: SecretStr | None = Field(default=None)
    gemini_model: str = Field(default="gemini-3.5-flash-lite", min_length=1)
    gemini_temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    gemini_timeout_seconds: float = Field(default=30.0, gt=0.0)

    # Job provider configuration
    default_job_provider: str = Field(default="youth4work", min_length=1)
    youth4work_base_url: str = Field(
        default="https://mcp.youth4work.com/api/v1/public/tools/search_jobs",
        min_length=1,
    )
    job_provider_timeout_seconds: float = Field(default=15.0, gt=0.0)
    job_provider_max_retries: int = Field(default=2, ge=0, le=5)

    # Adzuna API configuration
    adzuna_app_id: SecretStr | None = Field(default=None)
    adzuna_app_key: SecretStr | None = Field(default=None)
    adzuna_default_country: str = Field(default="us", min_length=2, max_length=2)
    adzuna_timeout_seconds: float = Field(default=15.0, gt=0.0)
    adzuna_max_retries: int = Field(default=2, ge=0, le=5)

    # Agent workflow thresholds
    min_postings_threshold: int = Field(default=15, ge=1)
    max_broaden_retries: int = Field(default=2, ge=0, le=2)
    analysis_batch_size: int = Field(default=200, ge=1, le=200)

    # Observability
    log_level: str = Field(default="INFO")

    @field_validator("default_job_provider")
    @classmethod
    def _normalize_provider_name(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("adzuna_default_country")
    @classmethod
    def _normalize_country_code(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        return value.strip().upper()

    def require_gemini_api_key(self) -> str:
        """Return the Gemini API key or raise a clear configuration error."""
        if _is_missing_or_placeholder(self.gemini_api_key):
            raise ValueError(
                "GEMINI_API_KEY is missing or still set to a placeholder in .env."
            )
        assert self.gemini_api_key is not None
        return self.gemini_api_key.get_secret_value().strip()

    def require_adzuna_credentials(self) -> tuple[str, str]:
        """Return (app_id, app_key) for Adzuna or raise a clear configuration error."""
        if _is_missing_or_placeholder(self.adzuna_app_id) or _is_missing_or_placeholder(
            self.adzuna_app_key
        ):
            raise ValueError(
                "ADZUNA_APP_ID or ADZUNA_APP_KEY is missing or still a placeholder in .env."
            )
        assert self.adzuna_app_id is not None and self.adzuna_app_key is not None
        return (
            self.adzuna_app_id.get_secret_value().strip(),
            self.adzuna_app_key.get_secret_value().strip(),
        )

    def redact_secrets(self, text: str) -> str:
        """Mask any configured secret values inside logs or error strings."""
        redacted = text
        for secret in (self.gemini_api_key, self.adzuna_app_id, self.adzuna_app_key):
            if secret is not None:
                raw = secret.get_secret_value().strip()
                if raw:
                    redacted = redacted.replace(raw, "[REDACTED]")
        return redacted


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from .env and environment."""
    return Settings()


class _SecretRedactingFilter(logging.Filter):
    """Strip configured secret values from log records so keys never reach log output."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            redacted = get_settings().redact_secrets(message)
        except Exception:  # noqa: BLE001 - logging must never raise
            return True
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(level: str | None = None) -> None:
    """Configure structured standard logging for CLI and services."""
    resolved_level = (level or get_settings().log_level).upper()
    logging.basicConfig(
        level=getattr(logging, resolved_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    # Attach to root handlers so propagated records (e.g. httpx request URLs that carry
    # Adzuna credentials as query parameters) are redacted before being written.
    redacting_filter = _SecretRedactingFilter()
    for handler in logging.getLogger().handlers:
        handler.addFilter(redacting_filter)
