"""Pydantic v2 schemas for agent state, job postings, analytics, and market briefs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WorkMode = Literal["remote", "hybrid", "onsite", "unspecified"]
SalaryPeriod = Literal["annual", "monthly", "hourly", "daily", "unknown"]
KnownSalaryPeriod = Literal["annual", "monthly", "hourly", "daily"]
SalaryKind = Literal["disclosed", "predicted"]
ConfidenceLevel = Literal["High", "Medium", "Low"]
HiringOutlookLabel = Literal["Favourable", "Competitive", "Hard to fill"]


class HiringRequest(BaseModel):
    """Normalized hiring request supplied by the user."""

    model_config = ConfigDict(str_strip_whitespace=True)

    role: str = Field(min_length=1, description="Target job title or role.")
    location: str = Field(min_length=1, description="Target city, state, or country.")
    seniority: str | None = Field(default=None, description="Optional seniority level.")
    work_mode: WorkMode = Field(
        default="unspecified",
        description="Optional work arrangement preference.",
    )
    preferred_currency: str | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="Optional 3-letter ISO currency code (e.g. USD, INR, GBP).",
    )
    target_postings: int = Field(
        default=50,
        ge=5,
        le=500,
        description="Target number of postings to gather for analysis.",
    )

    @field_validator("preferred_currency")
    @classmethod
    def _uppercase_currency(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None


class ClarityAssessment(BaseModel):
    """Structured LLM assessment of whether the hiring request needs clarification."""

    is_clear: bool = Field(
        description="True when role and location are specific enough to search."
    )
    ambiguities: list[str] = Field(
        default_factory=list,
        description="Specific ambiguities detected in role or location.",
    )
    clarifying_questions: list[str] = Field(
        default_factory=list,
        description="1 to 3 targeted questions for the user when is_clear is False.",
    )
    reasoning: str = Field(
        min_length=1,
        description="Brief explanation of the clarity decision.",
    )

    @model_validator(mode="after")
    def _validate_questions_against_clarity(self) -> "ClarityAssessment":
        cleaned = [q.strip() for q in self.clarifying_questions if q.strip()]
        if self.is_clear:
            self.clarifying_questions = []
            return self
        if not cleaned:
            raise ValueError(
                "clarifying_questions must contain 1-3 questions when is_clear is False."
            )
        if len(cleaned) > 3:
            raise ValueError(
                "clarifying_questions must contain at most 3 questions."
            )
        self.clarifying_questions = cleaned
        return self


class SearchPlan(BaseModel):
    """Search parameters derived from the request and any user clarifications."""

    primary_role: str = Field(min_length=1)
    title_variants: list[str] = Field(default_factory=list)
    location_query: str = Field(min_length=1)
    country_code: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "Resolved 2-letter market country, or None when it cannot be determined. "
            "Never silently defaulted, so an unresolved market is reported as a "
            "coverage limitation instead of being searched as an assumed country."
        ),
    )
    max_days_old: int = Field(default=30, ge=1, le=365)
    target_postings: int = Field(default=50, ge=5, le=500)
    broadening_notes: list[str] = Field(default_factory=list)

    @field_validator("country_code")
    @classmethod
    def _lowercase_country(cls, value: str | None) -> str | None:
        return value.strip().lower() if value is not None else None


class SourceAttribution(BaseModel):
    """Provenance record for a posting (supports cross-provider duplicate merging)."""

    source: str = Field(min_length=1)
    provider_job_id: str | None = None
    url: str | None = None


class JobPosting(BaseModel):
    """Canonical job posting normalized from an external jobs API."""

    posting_id: str = Field(min_length=1)
    source: str = Field(default="adzuna", min_length=1)
    provider_job_id: str | None = None
    title: str = Field(min_length=1)
    company: str | None = None
    location: str | None = None
    country_code: str | None = None
    created_at: datetime | None = None
    posted_raw: str | None = None
    url: str | None = None
    description: str = ""
    category: str | None = None
    contract_type: str | None = None
    contract_time: str | None = None
    experience_years: str | None = None
    skills: list[str] = Field(default_factory=list)
    is_government: bool | None = None
    source_attributions: list[SourceAttribution] = Field(default_factory=list)

    # Compensation fields: never fabricate or silently assume period/currency.
    salary_min: float | None = Field(default=None, ge=0.0)
    salary_max: float | None = Field(default=None, ge=0.0)
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    salary_period: SalaryPeriod = Field(
        default="unknown",
        description="Explicit pay period; 'unknown' when source does not reliably specify it.",
    )
    salary_is_predicted: bool | None = Field(
        default=None,
        description="False=disclosed, True=API-predicted, None=unspecified by source.",
    )

    @field_validator("experience_years", mode="before")
    @classmethod
    def _coerce_experience_years(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @field_validator("salary_currency")
    @classmethod
    def _uppercase_salary_currency(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @model_validator(mode="after")
    def _validate_salary_bounds(self) -> "JobPosting":
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_max < self.salary_min
        ):
            raise ValueError("salary_max cannot be less than salary_min.")
        return self

    @property
    def has_salary(self) -> bool:
        """Return True when at least one numeric salary bound is present."""
        return self.salary_min is not None or self.salary_max is not None

    @property
    def is_comparable_disclosed_salary(self) -> bool:
        """Return True only when pay is disclosed, currency is known, and period is known."""
        return (
            self.has_salary
            and self.salary_is_predicted is False
            and self.salary_currency is not None
            and self.salary_period != "unknown"
        )


class SalaryBandStats(BaseModel):
    """Deterministic compensation statistics for one currency, period, and salary kind."""

    currency: str = Field(min_length=3, max_length=3)
    period: KnownSalaryPeriod
    salary_kind: SalaryKind
    posting_count: int = Field(ge=1)
    posting_ids: list[str] = Field(min_length=1)
    min_value: float = Field(ge=0.0)
    p25_value: float = Field(ge=0.0)
    median_value: float = Field(ge=0.0)
    p75_value: float = Field(ge=0.0)
    max_value: float = Field(ge=0.0)


class CompensationSummary(BaseModel):
    """Summary separating disclosed, predicted, unknown-period, and missing salaries."""

    total_postings: int = Field(ge=0)
    disclosed_comparable_count: int = Field(ge=0)
    disclosed_unknown_period_count: int = Field(ge=0)
    predicted_count: int = Field(ge=0)
    missing_salary_count: int = Field(ge=0)
    disclosed_share: float = Field(ge=0.0, le=1.0)
    disclosed_bands: list[SalaryBandStats] = Field(default_factory=list)
    predicted_bands: list[SalaryBandStats] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class EmployerCount(BaseModel):
    """Employer demand frequency traced back to posting IDs."""

    company: str = Field(min_length=1)
    posting_count: int = Field(ge=1)
    posting_ids: list[str] = Field(min_length=1)


class SkillCount(BaseModel):
    """Canonical skill count counted at most once per posting."""

    skill: str = Field(min_length=1)
    posting_count: int = Field(ge=1)
    share_of_postings: float = Field(ge=0.0, le=1.0)
    variants_merged: list[str] = Field(default_factory=list)
    posting_ids: list[str] = Field(min_length=1)


class MarketAnalytics(BaseModel):
    """Deterministic Python analytics computed across deduplicated postings."""

    total_postings: int = Field(ge=0)
    recency_counts: dict[str, int] = Field(default_factory=dict)
    top_employers: list[EmployerCount] = Field(default_factory=list)
    compensation: CompensationSummary
    top_skills: list[SkillCount] = Field(default_factory=list)
    sample_limitations: list[str] = Field(default_factory=list)


class MarketInsight(BaseModel):
    """Single evidence-backed finding for the final brief."""

    statement: str = Field(min_length=1)
    confidence: ConfidenceLevel
    posting_count: int = Field(ge=0)
    evidence_note: str = Field(min_length=1)


class HiringRecommendation(BaseModel):
    """Actionable campaign recommendations grounded in the brief."""

    suggested_title: str = Field(min_length=1)
    salary_band_guidance: str = Field(min_length=1)
    lead_skills: list[str] = Field(default_factory=list)


class HiringOutlook(BaseModel):
    """Overall market difficulty rating with a one-line justification."""

    label: HiringOutlookLabel
    reason: str = Field(min_length=1)


class MarketBrief(BaseModel):
    """Final client-ready talent market brief."""

    role: str = Field(min_length=1)
    location: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    insights: list[MarketInsight] = Field(min_length=1)
    recommendations: HiringRecommendation
    hiring_outlook: HiringOutlook
    run_notes: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
