"""Tests for the deterministic analytics module (Milestone 3)."""

from __future__ import annotations

from datetime import datetime


from app.analysis.analytics import (
    compute_market_analytics,
    _normalize_skill,
    _percentile,
)
from app.schemas import (
    HiringRequest,
    JobPosting,
    SearchPlan,
    SalaryPeriod,
)


def _posting(
    posting_id: str,
    *,
    company: str | None = "Acme",
    location: str | None = "Bangalore",
    created_at: datetime | None = None,
    country_code: str = "in",
    skills: list[str] | None = None,
    salary_min: float | None = None,
    salary_max: float | None = None,
    salary_currency: str | None = None,
    salary_period: SalaryPeriod = "unknown",
    salary_is_predicted: bool | None = None,
) -> JobPosting:
    return JobPosting(
        posting_id=posting_id,
        source="youth4work",
        provider_job_id=posting_id,
        title="Data Analyst",
        company=company,
        location=location,
        country_code=country_code,
        created_at=created_at,
        skills=list(skills or []),
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=salary_currency,
        salary_period=salary_period,
        salary_is_predicted=salary_is_predicted,
    )


def _request() -> HiringRequest:
    return HiringRequest(role="Data Analyst", location="Bangalore")


def _plan() -> SearchPlan:
    return SearchPlan(
        primary_role="Data Analyst",
        location_query="Bangalore",
        country_code="in",
    )


# ---------------------------------------------------------------------------
# Empty postings
# ---------------------------------------------------------------------------

def test_analytics_empty_postings() -> None:
    analytics = compute_market_analytics([], [], _request(), _plan())
    assert analytics.total_postings == 0
    assert analytics.recency_counts == {}
    assert analytics.top_employers == []
    assert analytics.top_skills == []
    assert analytics.compensation.total_postings == 0
    assert analytics.compensation.disclosed_comparable_count == 0
    assert analytics.compensation.missing_salary_count == 0
    assert any("No postings" in lim for lim in analytics.sample_limitations)


# ---------------------------------------------------------------------------
# Two postings with no salary data
# ---------------------------------------------------------------------------

def test_analytics_two_postings_no_salary() -> None:
    p1 = _posting("p1", company="Acme", location="Bangalore", skills=["SQL", "Python"])
    p2 = _posting("p2", company="Beta", location="Bangalore", skills=["Python"])
    analytics = compute_market_analytics([p1, p2], [], _request(), _plan())

    assert analytics.total_postings == 2
    assert analytics.compensation.missing_salary_count == 2
    assert analytics.compensation.disclosed_comparable_count == 0
    assert analytics.compensation.disclosed_share == 0.0
    python = next(s for s in analytics.top_skills if s.skill == "Python")
    assert python.posting_count == 2
    sql = next(s for s in analytics.top_skills if s.skill == "SQL")
    assert sql.posting_count == 1


# ---------------------------------------------------------------------------
# Missing and inconsistent salary data
# ---------------------------------------------------------------------------

def test_analytics_missing_salary_fields_handled() -> None:
    p1 = _posting("p1", salary_min=None, salary_max=None)  # missing
    p2 = _posting("p2", salary_min=60000, salary_max=None, salary_currency="INR", salary_period="monthly", salary_is_predicted=False)
    p3 = _posting("p3", salary_min=5000, salary_max=7000, salary_currency="USD", salary_period="hourly", salary_is_predicted=False)
    analytics = compute_market_analytics([p1, p2, p3], [], _request(), _plan())

    comp = analytics.compensation
    assert comp.missing_salary_count == 1
    assert comp.disclosed_comparable_count == 2  # p2 and p3
    assert comp.disclosed_unknown_period_count == 0
    assert comp.predicted_count == 0


# ---------------------------------------------------------------------------
# Different currencies and salary periods (never mixed)
# ---------------------------------------------------------------------------

def test_analytics_different_currencies_and_periods_not_mixed() -> None:
    postings = [
        _posting("p1", salary_min=50000, salary_max=70000, salary_currency="INR", salary_period="annual", salary_is_predicted=False),
        _posting("p2", salary_min=4000, salary_max=6000, salary_currency="USD", salary_period="monthly", salary_is_predicted=False),
        _posting("p3", salary_min=30, salary_max=50, salary_currency="USD", salary_period="hourly", salary_is_predicted=False),
        _posting("p4", salary_min=60000, salary_max=90000, salary_currency="INR", salary_period="annual", salary_is_predicted=False),
    ]
    analytics = compute_market_analytics(postings, [], _request(), _plan())
    comp = analytics.compensation

    inr_annual = [b for b in comp.disclosed_bands if b.currency == "INR" and b.period == "annual"]
    usd_monthly = [b for b in comp.disclosed_bands if b.currency == "USD" and b.period == "monthly"]
    usd_hourly = [b for b in comp.disclosed_bands if b.currency == "USD" and b.period == "hourly"]

    assert len(inr_annual) == 1
    assert inr_annual[0].posting_count == 2  # p1 and p4
    assert len(usd_monthly) == 1
    assert usd_monthly[0].posting_count == 1
    assert len(usd_hourly) == 1
    assert usd_hourly[0].posting_count == 1

    # Representative value uses salary_max: p1 -> 70000, p4 -> 90000.
    band = inr_annual[0]
    assert band.min_value == 70000.0
    assert band.max_value == 90000.0
    assert band.median_value == 80000.0
    assert band.p25_value == 75000.0
    assert band.p75_value == 85000.0
    assert set(band.posting_ids) == {"p1", "p4"}


# ---------------------------------------------------------------------------
# Predicted vs employer-disclosed salary
# ---------------------------------------------------------------------------

def test_analytics_predicted_vs_disclosed_salary() -> None:
    postings = [
        _posting("p1", salary_min=50000, salary_max=70000, salary_currency="INR", salary_period="annual", salary_is_predicted=False),
        _posting("p2", salary_min=40000, salary_max=60000, salary_currency="INR", salary_period="annual", salary_is_predicted=True),
        _posting("p3", salary_min=None, salary_max=None),  # missing
    ]
    analytics = compute_market_analytics(postings, [], _request(), _plan())
    comp = analytics.compensation

    assert comp.disclosed_comparable_count == 1
    assert comp.predicted_count == 1
    assert comp.missing_salary_count == 1
    assert len(comp.disclosed_bands) == 1
    assert len(comp.predicted_bands) == 1
    assert comp.disclosed_bands[0].salary_kind == "disclosed"
    assert comp.predicted_bands[0].salary_kind == "predicted"
    assert comp.disclosed_bands[0].currency == "INR"


# ---------------------------------------------------------------------------
# Duplicate skills within a posting (counted at most once)
# ---------------------------------------------------------------------------

def test_analytics_duplicate_skills_within_posting_counted_once() -> None:
    p1 = _posting("p1", skills=["Python", "python", "PYTHON", "SQL", "sql"])
    analytics = compute_market_analytics([p1], [], _request(), _plan())
    python = next(s for s in analytics.top_skills if s.skill == "Python")
    assert python.posting_count == 1  # counted once despite 3 variants
    assert "python" in python.variants_merged or "PYTHON" in python.variants_merged


# ---------------------------------------------------------------------------
# Skill normalization
# ---------------------------------------------------------------------------

def test_skill_normalization_aliases() -> None:
    assert _normalize_skill("js") == "JavaScript"
    assert _normalize_skill("JavaScript") == "JavaScript"
    assert _normalize_skill("py") == "Python"
    assert _normalize_skill("react") == "React"
    assert _normalize_skill("c++") == "C++"
    assert _normalize_skill("aws") == "AWS"
    assert _normalize_skill("ml") == "Machine Learning"
    # Unknown skill is left as-is (stripped).
    assert _normalize_skill("ObscureTool") == "ObscureTool"


def test_analytics_skill_normalization_across_postings() -> None:
    p1 = _posting("p1", skills=["js", "python"])
    p2 = _posting("p2", skills=["JavaScript", "Python"])
    p3 = _posting("p3", skills=["React", "react"])
    analytics = compute_market_analytics([p1, p2, p3], [], _request(), _plan())

    by_skill = {s.skill: s for s in analytics.top_skills}
    assert by_skill["JavaScript"].posting_count == 2  # p1 (js) + p2 (JavaScript)
    assert by_skill["Python"].posting_count == 2  # p1 (py) + p2 (Python)
    assert by_skill["React"].posting_count == 1  # p3 dedupes react/React


# ---------------------------------------------------------------------------
# Percentile helper
# ---------------------------------------------------------------------------

def test_percentile_deterministic() -> None:
    vals = [10, 20, 30, 40, 50]
    assert _percentile(vals, 50) == 30.0
    assert _percentile(vals, 25) == 20.0
    assert _percentile(vals, 75) == 40.0
    assert _percentile([42], 50) == 42.0
    assert _percentile([], 50) == 0.0


# ---------------------------------------------------------------------------
# More than 200 postings (analytics handles large samples)
# ---------------------------------------------------------------------------

def test_analytics_more_than_200_postings() -> None:
    postings = [
        _posting(f"p{i:03d}", company=f"Co {i % 10}", location="Bangalore",
                 skills=["Python", "SQL"])
        for i in range(250)
    ]
    analytics = compute_market_analytics(postings, [], _request(), _plan())
    assert analytics.total_postings == 250
    python = next(s for s in analytics.top_skills if s.skill == "Python")
    assert python.posting_count == 250
    assert len(analytics.top_employers) == 10
