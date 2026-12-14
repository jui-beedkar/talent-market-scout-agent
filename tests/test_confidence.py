"""Tests for the confidence assessment module (Milestone 3)."""

from __future__ import annotations

from app.analysis.confidence import assess_confidence
from app.schemas import (
    CompensationSummary,
    EmployerCount,
    HiringRequest,
    MarketAnalytics,
    SkillCount,
)


def _analytics(
    total: int = 0,
    *,
    disclosed_share: float = 0.0,
    disclosed_comparable: int = 0,
    recency_counts: dict[str, int] | None = None,
    top_employers: list | None = None,
    top_skills: list | None = None,
):
    comp = CompensationSummary(
        total_postings=total,
        disclosed_comparable_count=disclosed_comparable,
        disclosed_unknown_period_count=0,
        predicted_count=0,
        missing_salary_count=total - disclosed_comparable,
        disclosed_share=disclosed_share,
    )
    return MarketAnalytics(
        total_postings=total,
        recency_counts=recency_counts or {},
        top_employers=top_employers or [],
        compensation=comp,
        top_skills=top_skills or [],
    )


def _request(location: str = "Bangalore") -> HiringRequest:
    return HiringRequest(role="Data Analyst", location=location)


# ---------------------------------------------------------------------------
# Empty postings -> Low
# ---------------------------------------------------------------------------

def test_confidence_empty_postings_low() -> None:
    level, reason = assess_confidence(_analytics(0), _request(), [], 15)
    assert level == "Low"
    assert "no postings" in reason.lower()


# ---------------------------------------------------------------------------
# Two postings -> never High
# ---------------------------------------------------------------------------

def test_confidence_two_postings_never_high() -> None:
    analytics = _analytics(
        total=2,
        disclosed_share=1.0,
        disclosed_comparable=2,
        recency_counts={"0-7 days": 2},
        top_employers=[
            EmployerCount(company="Acme", posting_count=1, posting_ids=["p1"]),
            EmployerCount(company="Beta", posting_count=1, posting_ids=["p2"]),
        ],
        top_skills=[
            SkillCount(skill="Python", posting_count=2, share_of_postings=1.0, posting_ids=["p1", "p2"]),
        ],
    )
    level, reason = assess_confidence(analytics, _request(), [], 15)
    assert level == "Low"
    assert "2 posting" in reason or "small" in reason.lower()


# ---------------------------------------------------------------------------
# Low sample confidence
# ---------------------------------------------------------------------------

def test_confidence_low_sample_confidence() -> None:
    analytics = _analytics(
        total=3,
        disclosed_share=0.0,
        disclosed_comparable=0,
        recency_counts={"undated": 3},
        top_employers=[],
        top_skills=[],
    )
    level, reason = assess_confidence(analytics, _request(), [], 15)
    assert level == "Low"
    assert reason


# ---------------------------------------------------------------------------
# High confidence sample
# ---------------------------------------------------------------------------

def test_confidence_high_confidence_sample() -> None:
    analytics = _analytics(
        total=50,
        disclosed_share=0.8,
        disclosed_comparable=40,
        recency_counts={"0-7 days": 30, "8-30 days": 20},
        top_employers=[
            EmployerCount(company=f"Co {i}", posting_count=5, posting_ids=[f"p{i}"])
            for i in range(10)
        ],
        top_skills=[
            SkillCount(skill=f"Skill {i}", posting_count=10, share_of_postings=0.2, posting_ids=[f"p{i}"])
            for i in range(8)
        ],
    )
    level, reason = assess_confidence(analytics, _request(), [], 15)
    assert level == "High"
    assert reason


# ---------------------------------------------------------------------------
# Medium confidence
# ---------------------------------------------------------------------------

def test_confidence_medium_confidence_sample() -> None:
    analytics = _analytics(
        total=20,
        disclosed_share=0.4,
        disclosed_comparable=8,
        recency_counts={"8-30 days": 10, "undated": 10},
        top_employers=[
            EmployerCount(company=f"Co {i}", posting_count=5, posting_ids=[f"p{i}"])
            for i in range(3)
        ],
        top_skills=[
            SkillCount(skill=f"Skill {i}", posting_count=5, share_of_postings=0.25, posting_ids=[f"p{i}"])
            for i in range(4)
        ],
    )
    level, reason = assess_confidence(analytics, _request(), [], 15)
    assert level == "Medium"
    assert reason


# ---------------------------------------------------------------------------
# Coverage limitation lowers confidence
# ---------------------------------------------------------------------------

def test_confidence_coverage_limitation_lowers_confidence() -> None:
    analytics = _analytics(total=50, disclosed_share=0.8, disclosed_comparable=40)
    meta = [
        {"provider": "youth4work", "coverage_limited": True, "errors": ["does not support us"]},
    ]
    level, reason = assess_confidence(analytics, _request(location="Austin"), meta, 15)
    assert "coverage limitation" in reason.lower()
    assert level in ("Low", "Medium")
