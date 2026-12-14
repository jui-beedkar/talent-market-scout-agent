"""Tests for the per-run output writer (Milestone 4)."""

from __future__ import annotations

import json
from pathlib import Path


from app.analysis.output_writer import (
    new_run_id,
    run_dir,
    write_run_artifacts,
    load_run_metadata,
    list_runs,
)
from app.schemas import (
    HiringRequest,
    MarketAnalytics,
    MarketBrief,
    MarketInsight,
    CompensationSummary,
    HiringOutlook,
    HiringRecommendation,
)


def _make_analytics(total: int = 0) -> MarketAnalytics:
    comp = CompensationSummary(
        total_postings=total,
        disclosed_comparable_count=0,
        disclosed_unknown_period_count=0,
        predicted_count=0,
        missing_salary_count=total,
        disclosed_share=0.0,
    )
    return MarketAnalytics(
        total_postings=total,
        recency_counts={},
        top_employers=[],
        compensation=comp,
        top_skills=[],
        sample_limitations=[],
    )


def _make_brief(role: str = "Data Analyst", location: str = "Bangalore", total: int = 0) -> MarketBrief:
    outlook = HiringOutlook(
        label="Hard to fill",
        reason="Test outlook reason.",
    )
    recommendations = HiringRecommendation(
        suggested_title=role,
        salary_band_guidance="No salary data available.",
        lead_skills=[],
    )
    return MarketBrief(
        role=role,
        location=location,
        summary="Test summary.",
        insights=[
            MarketInsight(
                statement="Test insight statement.",
                confidence="Low",
                posting_count=total,
                evidence_note="Test evidence note.",
            )
        ],
        recommendations=recommendations,
        hiring_outlook=outlook,
        run_notes=[],
    )


# ---------------------------------------------------------------------------
# Unique run directories
# ---------------------------------------------------------------------------

def test_new_run_id_is_unique() -> None:
    id1 = new_run_id()
    id2 = new_run_id()
    assert id1 != id2
    assert len(id1) == 32  # uuid4 hex


def test_run_dir_creates_unique_paths(tmp_path: Path) -> None:
    id1 = new_run_id()
    id2 = new_run_id()
    d1 = run_dir(id1, tmp_path)
    d2 = run_dir(id2, tmp_path)
    assert d1 != d2


# ---------------------------------------------------------------------------
# Artifact generation
# ---------------------------------------------------------------------------

def test_write_run_artifacts_creates_all_files(tmp_path: Path) -> None:
    run_id = new_run_id()
    request = HiringRequest(role="Data Analyst", location="Bangalore")
    analytics = _make_analytics(2)
    brief = _make_brief(total=2)

    written = write_run_artifacts(
        run_id=run_id,
        hiring_request=request,
        clarity_assessment=None,
        clarification_answers=None,
        search_plan=None,
        source_metadata=[],
        postings=[],
        analytics=analytics,
        brief=brief,
        errors=[],
        run_notes=[],
        runs_root=tmp_path,
    )

    # All expected files exist.
    for name in ("transcript", "postings", "analytics", "brief_json", "brief_md", "run_metadata"):
        assert name in written
        assert written[name].exists()

    # Directory is output/runs/<run_id>/
    expected_dir = tmp_path / run_id
    assert written["transcript"].parent == expected_dir

    # JSON files parse correctly.
    transcript = json.loads(written["transcript"].read_text(encoding="utf-8"))
    assert transcript["run_id"] == run_id
    assert transcript["hiring_request"]["role"] == "Data Analyst"

    brief_json = json.loads(written["brief_json"].read_text(encoding="utf-8"))
    assert brief_json["role"] == "Data Analyst"
    assert brief_json["location"] == "Bangalore"

    md = written["brief_md"].read_text(encoding="utf-8")
    assert "# Talent Market Brief:" in md

    metadata = json.loads(written["run_metadata"].read_text(encoding="utf-8"))
    assert metadata["run_id"] == run_id
    assert metadata["status"] == "completed"


def test_write_run_artifacts_zero_postings(tmp_path: Path) -> None:
    run_id = new_run_id()
    analytics = _make_analytics(0)
    brief = _make_brief(role="Engineer", location="Austin", total=0)

    written = write_run_artifacts(
        run_id=run_id,
        hiring_request=HiringRequest(role="Engineer", location="Austin"),
        clarity_assessment=None,
        clarification_answers=None,
        search_plan=None,
        source_metadata=[{"provider": "youth4work", "coverage_limited": True, "records_retrieved": 0}],
        postings=[],
        analytics=analytics,
        brief=brief,
        errors=["coverage limitation"],
        run_notes=["coverage limitation noted"],
        runs_root=tmp_path,
    )

    assert written["postings"].exists()
    postings_data = json.loads(written["postings"].read_text(encoding="utf-8"))
    assert postings_data == []

    brief_data = json.loads(written["brief_json"].read_text(encoding="utf-8"))
    assert brief_data["role"] == "Engineer"
    assert brief_data["location"] == "Austin"


# ---------------------------------------------------------------------------
# No overwriting between runs
# ---------------------------------------------------------------------------

def test_no_overwriting_between_runs(tmp_path: Path) -> None:
    request = HiringRequest(role="Role A", location="Loc A")
    analytics = _make_analytics(1)
    brief = _make_brief(total=1)

    write_run_artifacts(
        run_id="run-aaa",
        hiring_request=request,
        clarity_assessment=None,
        clarification_answers=None,
        search_plan=None,
        source_metadata=[],
        postings=[],
        analytics=analytics,
        brief=brief,
        errors=[],
        run_notes=[],
        runs_root=tmp_path,
    )
    first_md = (tmp_path / "run-aaa" / "brief.md").read_text(encoding="utf-8")

    brief_b = _make_brief(role="Role B", location="Loc B")
    write_run_artifacts(
        run_id="run-bbb",
        hiring_request=HiringRequest(role="Role B", location="Loc B"),
        clarity_assessment=None,
        clarification_answers=None,
        search_plan=None,
        source_metadata=[],
        postings=[],
        analytics=analytics,
        brief=brief_b,
        errors=[],
        run_notes=[],
        runs_root=tmp_path,
    )
    # First run's files must be unchanged.
    assert (tmp_path / "run-aaa" / "brief.md").read_text(encoding="utf-8") == first_md
    # Second run has its own directory.
    assert (tmp_path / "run-bbb" / "brief.md").exists()


# ---------------------------------------------------------------------------
# Load and list
# ---------------------------------------------------------------------------

def test_load_run_metadata(tmp_path: Path) -> None:
    write_run_artifacts(
        run_id="run-meta",
        hiring_request=HiringRequest(role="Data Analyst", location="Bangalore"),
        clarity_assessment=None,
        clarification_answers=None,
        search_plan=None,
        source_metadata=[],
        postings=[],
        analytics=_make_analytics(0),
        brief=_make_brief(total=0),
        errors=[],
        run_notes=[],
        runs_root=tmp_path,
    )
    metadata = load_run_metadata("run-meta", tmp_path)
    assert metadata is not None
    assert metadata["run_id"] == "run-meta"
    assert metadata["status"] == "completed"

    assert load_run_metadata("nonexistent", tmp_path) is None


def test_list_runs(tmp_path: Path) -> None:
    write_run_artifacts(
        run_id="run-1",
        hiring_request=HiringRequest(role="Role 1", location="Loc 1"),
        clarity_assessment=None,
        clarification_answers=None,
        search_plan=None,
        source_metadata=[],
        postings=[],
        analytics=_make_analytics(1),
        brief=_make_brief(total=1),
        errors=[],
        run_notes=[],
        runs_root=tmp_path,
    )
    write_run_artifacts(
        run_id="run-2",
        hiring_request=HiringRequest(role="Role 2", location="Loc 2"),
        clarity_assessment=None,
        clarification_answers=None,
        search_plan=None,
        source_metadata=[],
        postings=[],
        analytics=_make_analytics(2),
        brief=_make_brief(total=2),
        errors=[],
        run_notes=[],
        runs_root=tmp_path,
    )
    runs = list_runs(tmp_path)
    assert len(runs) == 2
    run_ids = {r["run_id"] for r in runs}
    assert run_ids == {"run-1", "run-2"}
