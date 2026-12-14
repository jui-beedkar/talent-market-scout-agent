"""Tests for the final brief generation module (Milestone 3)."""

from __future__ import annotations

from pathlib import Path


from app.analysis.report import (
    generate_brief,
    write_brief_json,
    write_brief_markdown,
    write_brief_files,
    _brief_to_markdown,
)
from app.schemas import (
    HiringOutlook,
    HiringRequest,
    MarketAnalytics,
    CompensationSummary,
    SalaryBandStats,
)


def _analytics(total: int = 0, *, disclosed_share: float = 0.0) -> MarketAnalytics:
    disclosed = int(total * disclosed_share) if total else 0
    comp = CompensationSummary(
        total_postings=total,
        disclosed_comparable_count=disclosed,
        disclosed_unknown_period_count=0,
        predicted_count=0,
        missing_salary_count=total - disclosed,
        disclosed_share=disclosed_share,
    )
    return MarketAnalytics(
        total_postings=total,
        recency_counts={},
        top_employers=[],
        compensation=comp,
        top_skills=[],
        sample_limitations=[],
    )


def _request():
    from app.schemas import HiringRequest

    return HiringRequest(role="Data Analyst", location="Bangalore")


# ---------------------------------------------------------------------------
# Zero postings -> useful report explaining why no analysis
# ---------------------------------------------------------------------------

def test_brief_zero_postings_useful_report(tmp_path: Path) -> None:
    analytics = _analytics(0)
    outlook = HiringOutlook(
        label="Hard to fill",
        reason="No postings retrieved; outlook is provisional.",
    )
    brief = generate_brief(
        analytics=analytics,
        confidence_level="Low",
        confidence_reason="No data available.",
        outlook=outlook,
        request=_request(),
        llm_skills=None,
        source_metadata=[],
        run_notes=[],
    )

    assert brief.role == "Data Analyst"
    assert brief.location == "Bangalore"
    assert "No job postings" in brief.summary or "no job postings" in brief.summary.lower()
    assert brief.hiring_outlook.label == "Hard to fill"
    assert len(brief.insights) >= 1
    assert any("zero postings" in i.statement.lower() or "No postings" in i.statement for i in brief.insights)
    # Salary band guidance should not be fabricated.
    assert "No salary band" in brief.recommendations.salary_band_guidance or "cannot" in brief.recommendations.salary_band_guidance.lower()

    # Files written.
    json_path, md_path = write_brief_files(brief, analytics, output_dir=tmp_path)
    assert json_path.exists()
    assert md_path.exists()
    assert json_path.name == "brief.json"
    assert md_path.name == "brief.md"

    # JSON parses back to a brief.
    import json as _json

    data = _json.loads(json_path.read_text(encoding="utf-8"))
    assert data["role"] == "Data Analyst"
    assert data["location"] == "Bangalore"

    # Markdown contains key sections.
    md = md_path.read_text(encoding="utf-8")
    assert "# Talent Market Brief:" in md
    assert "Executive Summary" in md
    assert "Hiring Outlook" in md
    assert "Limitations and Assumptions" in md


# ---------------------------------------------------------------------------
# Brief with data -> bands, skills, recommendations present
# ---------------------------------------------------------------------------

def test_brief_with_data_bands_and_skills(tmp_path: Path) -> None:
    comp = CompensationSummary(
        total_postings=3,
        disclosed_comparable_count=2,
        disclosed_unknown_period_count=0,
        predicted_count=0,
        missing_salary_count=1,
        disclosed_share=0.67,
        disclosed_bands=[
            SalaryBandStats(
                currency="INR",
                period="annual",
                salary_kind="disclosed",
                posting_count=2,
                posting_ids=["p1", "p2"],
                min_value=50000.0,
                p25_value=55000.0,
                median_value=60000.0,
                p75_value=65000.0,
                max_value=70000.0,
            )
        ],
        predicted_bands=[],
        notes=[],
    )
    analytics = _analytics(3, disclosed_share=0.67)
    # Override compensation with the richer one.
    analytics = MarketAnalytics(
        total_postings=3,
        recency_counts={"0-7 days": 2, "undated": 1},
        top_employers=[],
        compensation=comp,
        top_skills=[],
        sample_limitations=[],
    )
    outlook = HiringOutlook(
        label="Competitive",
        reason="Moderate demand observed.",
    )
    brief = generate_brief(
        analytics=analytics,
        confidence_level="Medium",
        confidence_reason="Moderate sample.",
        outlook=outlook,
        request=_request(),
        llm_skills={},
        source_metadata=[],
        run_notes=[],
    )

    assert "60000" in brief.recommendations.salary_band_guidance or "median" in brief.recommendations.salary_band_guidance.lower()
    md = _brief_to_markdown(brief, analytics)
    assert "Disclosed salary bands:" in md
    assert "INR" in md
    assert "annual" in md


# ---------------------------------------------------------------------------
# write_brief_json / write_brief_markdown individually
# ---------------------------------------------------------------------------

def test_write_brief_json_and_markdown_individually(tmp_path: Path) -> None:
    analytics = _analytics(0)
    outlook = HiringOutlook(label="Hard to fill", reason="No data.")
    brief = generate_brief(
        analytics=analytics,
        confidence_level="Low",
        confidence_reason="None.",
        outlook=outlook,
        request=_request(),
        llm_skills=None,
        source_metadata=[],
        run_notes=[],
    )

    jp = write_brief_json(brief, tmp_path / "out.json")
    mp = write_brief_markdown(brief, tmp_path / "out.md", analytics)
    assert jp.exists() and mp.exists()
    assert jp.suffix == ".json"
    assert mp.suffix == ".md"


# ---------------------------------------------------------------------------
# Unsupported country/provider coverage -> still produces a brief
# ---------------------------------------------------------------------------

def test_brief_unsupported_coverage_still_produces_report(tmp_path: Path) -> None:
    analytics = _analytics(0)
    analytics.sample_limitations = [
        "Source coverage limitation: youth4work covers IN only and does not support requested market 'US'."
    ]
    outlook = HiringOutlook(
        label="Hard to fill",
        reason="No postings retrieved for Data Analyst in Austin. Outlook is provisional.",
    )
    brief = generate_brief(
        analytics=analytics,
        confidence_level="Low",
        confidence_reason="Coverage-limited provider; zero postings.",
        outlook=outlook,
        request=HiringRequest(role="Data Analyst", location="Austin"),
        llm_skills=None,
        source_metadata=[{"provider": "youth4work", "coverage_limited": True, "records_retrieved": 0}],
        run_notes=["coverage limitation: youth4work IN only"],
    )

    assert brief.hiring_outlook.label == "Hard to fill"
    assert any("coverage limitation" in lim.lower() for lim in analytics.sample_limitations)
    json_path, md_path = write_brief_files(brief, analytics, output_dir=tmp_path)
    assert json_path.exists() and md_path.exists()
