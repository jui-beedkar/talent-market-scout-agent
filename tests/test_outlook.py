"""Tests for the hiring outlook module (Milestone 3)."""

from __future__ import annotations

from app.analysis.outlook import assess_outlook
from app.schemas import (
    CompensationSummary,
    EmployerCount,
    HiringOutlook,
    HiringRequest,
    MarketAnalytics,
    SkillCount,
)


def _analytics(
    total: int = 0,
    *,
    employer_count: int = 0,
    skill_count: int = 0,
    disclosed_comparable: int = 0,
):
    comp = CompensationSummary(
        total_postings=total,
        disclosed_comparable_count=disclosed_comparable,
        disclosed_unknown_period_count=0,
        predicted_count=0,
        missing_salary_count=total - disclosed_comparable,
        disclosed_share=(disclosed_comparable / total) if total else 0.0,
    )
    return MarketAnalytics(
        total_postings=total,
        top_employers=[
            EmployerCount(company=f"Co {i}", posting_count=2, posting_ids=[f"p{i}a", f"p{i}b"])
            for i in range(employer_count)
        ],
        top_skills=[
            SkillCount(skill=f"Skill {i}", posting_count=total, share_of_postings=1.0, posting_ids=[f"p{i}"])
            for i in range(skill_count)
        ],
        compensation=comp,
    )


def _request(role: str = "Data Analyst", location: str = "Bangalore") -> HiringRequest:
    return HiringRequest(role=role, location=location)


# ---------------------------------------------------------------------------
# Zero postings -> provisional, cannot be determined
# ---------------------------------------------------------------------------

def test_outlook_zero_postings_provisional() -> None:
    outlook = assess_outlook(_analytics(0), "Low", _request())
    assert outlook.label == "Hard to fill"
    assert "zero postings" in outlook.reason.lower()
    assert "provisional" in outlook.reason.lower() or "cannot be reliably determined" in outlook.reason.lower()


# ---------------------------------------------------------------------------
# Low confidence -> provisional
# ---------------------------------------------------------------------------

def test_outlook_low_confidence_provisional() -> None:
    outlook = assess_outlook(_analytics(3), "Low", _request())
    assert outlook.label == "Hard to fill"
    assert "provisional" in outlook.reason.lower() or "insufficient evidence" in outlook.reason.lower()


# ---------------------------------------------------------------------------
# Favourable: many postings + many employers
# ---------------------------------------------------------------------------

def test_outlook_favourable() -> None:
    outlook = assess_outlook(
        _analytics(total=30, employer_count=8, skill_count=6, disclosed_comparable=20),
        "High",
        _request(),
    )
    assert outlook.label == "Favourable"
    assert "favourable" in outlook.reason.lower()


# ---------------------------------------------------------------------------
# Competitive: moderate postings
# ---------------------------------------------------------------------------

def test_outlook_competitive() -> None:
    outlook = assess_outlook(
        _analytics(total=12, employer_count=4, skill_count=4, disclosed_comparable=5),
        "Medium",
        _request(),
    )
    assert outlook.label == "Competitive"
    assert outlook.reason


# ---------------------------------------------------------------------------
# Hard to fill: few postings / employers
# ---------------------------------------------------------------------------

def test_outlook_hard_to_fill() -> None:
    outlook = assess_outlook(
        _analytics(total=5, employer_count=1, skill_count=2, disclosed_comparable=1),
        "Medium",
        _request(),
    )
    assert outlook.label == "Hard to fill"
    assert outlook.reason


# ---------------------------------------------------------------------------
# Label is always one of the three allowed values; reason always present
# ---------------------------------------------------------------------------

def test_outlook_label_allowed_values() -> None:
    for total in (0, 5, 15, 30):
        for conf in ("High", "Medium", "Low"):
            outlook = assess_outlook(
                _analytics(total=total, employer_count=max(1, total // 5)),
                conf,
                _request(),
            )
            assert outlook.label in {"Favourable", "Competitive", "Hard to fill"}
            assert isinstance(outlook, HiringOutlook)
            assert outlook.reason
