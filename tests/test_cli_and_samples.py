"""Tests for CLI and sample artifact structure (Milestone 4)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from app.cli import app


# ---------------------------------------------------------------------------
# CLI basic
# ---------------------------------------------------------------------------

def test_cli_help() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "run" in result.output
    assert "list-runs" in result.output


def test_cli_run_help() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["run", "--help"])
    assert result.exit_code == 0
    assert "role" in result.output
    assert "location" in result.output


# ---------------------------------------------------------------------------
# Sample artifact structure
# ---------------------------------------------------------------------------

def _sample_dir(name: str) -> Path:
    return Path(__file__).resolve().parent.parent / "samples" / name


def test_sample_clear_request_artifacts_exist() -> None:
    sample_dir = _sample_dir("clear_request")
    assert sample_dir.is_dir(), f"Sample directory {sample_dir} does not exist"
    for artifact in (
        "transcript.json",
        "postings.json",
        "analytics.json",
        "brief.json",
        "brief.md",
        "run_metadata.json",
    ):
        assert (sample_dir / artifact).exists(), f"Missing {artifact} in {sample_dir}"


def test_sample_ambiguous_request_artifacts_exist() -> None:
    sample_dir = _sample_dir("ambiguous_request")
    assert sample_dir.is_dir(), f"Sample directory {sample_dir} does not exist"
    for artifact in (
        "transcript.json",
        "postings.json",
        "analytics.json",
        "brief.json",
        "brief.md",
        "run_metadata.json",
    ):
        assert (sample_dir / artifact).exists(), f"Missing {artifact} in {sample_dir}"


def test_sample_clear_request_brief_valid() -> None:
    brief_path = _sample_dir("clear_request") / "brief.json"
    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    assert brief["role"] == "Data Analyst"
    assert brief["location"] == "Bangalore"
    assert brief["hiring_outlook"]["label"] in {
        "Favourable", "Competitive", "Hard to fill",
    }
    assert len(brief["insights"]) >= 1
    assert "No salary data" in brief["recommendations"]["salary_band_guidance"] or "cannot" in brief["recommendations"]["salary_band_guidance"].lower()


def test_sample_ambiguous_request_brief_valid() -> None:
    brief_path = _sample_dir("ambiguous_request") / "brief.json"
    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    assert brief["role"] == "Software Engineer"
    assert brief["location"] == "Austin"
    assert brief["hiring_outlook"]["label"] == "Hard to fill"
    assert "provisional" in brief["hiring_outlook"]["reason"].lower() or "cannot be reliably determined" in brief["hiring_outlook"]["reason"].lower()
    assert "No job postings" in brief["summary"] or "no job postings" in brief["summary"].lower()


def test_sample_transcript_has_request_and_metadata() -> None:
    for sample_name in ("clear_request", "ambiguous_request"):
        transcript_path = _sample_dir(sample_name) / "transcript.json"
        transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
        assert "run_id" in transcript
        assert "hiring_request" in transcript
        assert "search_plan" in transcript or transcript["search_plan"] is None
        assert "source_metadata" in transcript
        assert "errors" in transcript
        assert "run_notes" in transcript
        assert "final_result" in transcript


def test_sample_postings_are_normalized() -> None:
    for sample_name in ("clear_request", "ambiguous_request"):
        postings_path = _sample_dir(sample_name) / "postings.json"
        postings = json.loads(postings_path.read_text(encoding="utf-8"))
        assert isinstance(postings, list)
        for posting in postings:
            assert "posting_id" in posting
            assert "title" in posting
            assert "source" in posting
            assert "source_attributions" in posting


def test_sample_analytics_valid() -> None:
    for sample_name in ("clear_request", "ambiguous_request"):
        analytics_path = _sample_dir(sample_name) / "analytics.json"
        analytics = json.loads(analytics_path.read_text(encoding="utf-8"))
        assert "total_postings" in analytics
        assert "compensation" in analytics
        assert "top_skills" in analytics
        assert "sample_limitations" in analytics
        # Unknown-period salaries excluded from bands.
        for band in analytics["compensation"].get("disclosed_bands", []):
            assert band["period"] != "unknown"
        for band in analytics["compensation"].get("predicted_bands", []):
            assert band["period"] != "unknown"


def test_sample_run_metadata_valid() -> None:
    for sample_name in ("clear_request", "ambiguous_request"):
        metadata_path = _sample_dir(sample_name) / "run_metadata.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        assert "run_id" in metadata
        assert "status" in metadata
        assert "artifacts" in metadata
        assert metadata["status"] == "completed"
