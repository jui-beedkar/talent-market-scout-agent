"""Per-run output directory management for Milestone 4.

Every graph run gets a unique output directory under ``output/runs/<run_id>/`` so
that runs never collide or overwrite one another. Each run directory contains:

- transcript.json      Full graph run record (request, clarification, plan,
                       provider metadata, errors, run notes, final result).
- postings.json        Normalized, deduplicated JobPosting records.
- analytics.json       Deterministic MarketAnalytics output.
- brief.json           Validated Pydantic MarketBrief report.
- brief.md             Human-readable Markdown brief.
- run_metadata.json    Run-level metadata (run id, status, timestamps, paths).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.analysis.report import write_brief_json, write_brief_markdown
from app.schemas import MarketAnalytics, MarketBrief, JobPosting

DEFAULT_RUNS_ROOT = Path("output") / "runs"


def new_run_id() -> str:
    """Generate a unique run ID (uuid4 hex)."""
    return uuid.uuid4().hex


def run_dir(run_id: str, runs_root: Path | str = DEFAULT_RUNS_ROOT) -> Path:
    """Return the output directory for a given run ID."""
    return Path(runs_root) / run_id


def _json_serializable(obj: Any) -> Any:
    """Convert a Pydantic model or dataclass-like object to a JSON-serializable dict."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if hasattr(obj, "__dict__"):
        return obj.__dict__
    return obj


def write_run_artifacts(
    run_id: str,
    *,
    hiring_request: Any,
    clarity_assessment: Any,
    clarification_answers: Any,
    search_plan: Any,
    source_metadata: list[dict[str, Any]],
    postings: list[JobPosting],
    analytics: MarketAnalytics,
    brief: MarketBrief,
    errors: list[str],
    run_notes: list[str],
    runs_root: Path | str = DEFAULT_RUNS_ROOT,
    status: str = "completed",
) -> dict[str, Path]:
    """Write all artifacts for a single graph run into its own directory.

    Parameters
    ----------
    run_id:
        Unique identifier for this run.
    hiring_request, clarity_assessment, clarification_answers, search_plan,
    source_metadata, postings, analytics, brief, errors, run_notes:
        Graph state captured at the end of the run.
    runs_root:
        Root directory for all runs (default ``output/runs``).
    status:
        Run status string (e.g. ``completed``, ``failed``).

    Returns
    -------
    dict[str, Path]
        Mapping of artifact name to written path.
    """
    directory = run_dir(run_id, runs_root)
    directory.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc)

    written: dict[str, Path] = {}

    # --- transcript.json ----------------------------------------------------
    transcript = {
        "run_id": run_id,
        "status": status,
        "generated_at": now.isoformat(),
        "hiring_request": _json_serializable(hiring_request),
        "clarity_assessment": _json_serializable(clarity_assessment),
        "clarification_answers": clarification_answers,
        "search_plan": _json_serializable(search_plan),
        "source_metadata": source_metadata,
        "errors": errors,
        "run_notes": run_notes,
        "final_result": _json_serializable(brief),
    }
    transcript_path = directory / "transcript.json"
    transcript_path.write_text(json.dumps(transcript, indent=2, default=str), encoding="utf-8")
    written["transcript"] = transcript_path

    # --- postings.json ------------------------------------------------------
    postings_path = directory / "postings.json"
    postings_path.write_text(
        json.dumps([_json_serializable(p) for p in postings], indent=2, default=str),
        encoding="utf-8",
    )
    written["postings"] = postings_path

    # --- analytics.json -----------------------------------------------------
    analytics_path = directory / "analytics.json"
    analytics_path.write_text(
        json.dumps(_json_serializable(analytics), indent=2, default=str), encoding="utf-8"
    )
    written["analytics"] = analytics_path

    # --- brief.json / brief.md ----------------------------------------------
    json_path = write_brief_json(brief, directory / "brief.json")
    md_path = write_brief_markdown(brief, directory / "brief.md", analytics)
    written["brief_json"] = json_path
    written["brief_md"] = md_path

    # --- run_metadata.json --------------------------------------------------
    run_metadata = {
        "run_id": run_id,
        "status": status,
        "generated_at": now.isoformat(),
        "role": getattr(hiring_request, "role", None),
        "location": getattr(hiring_request, "location", None),
        "total_postings": len(postings),
        "artifacts": {name: str(path) for name, path in written.items()},
    }
    metadata_path = directory / "run_metadata.json"
    metadata_path.write_text(json.dumps(run_metadata, indent=2, default=str), encoding="utf-8")
    written["run_metadata"] = metadata_path

    return written


def load_run_metadata(run_id: str, runs_root: Path | str = DEFAULT_RUNS_ROOT) -> dict[str, Any] | None:
    """Load run_metadata.json for a run, or None if not found."""
    metadata_path = run_dir(run_id, runs_root) / "run_metadata.json"
    if not metadata_path.exists():
        return None
    return json.loads(metadata_path.read_text(encoding="utf-8"))


def list_runs(runs_root: Path | str = DEFAULT_RUNS_ROOT) -> list[dict[str, Any]]:
    """List all run directories with their metadata, newest first."""
    root = Path(runs_root)
    if not root.exists():
        return []
    runs: list[dict[str, Any]] = []
    for entry in sorted(root.iterdir(), reverse=True):
        if not entry.is_dir():
            continue
        metadata = load_run_metadata(entry.name, root)
        if metadata is None:
            metadata = {"run_id": entry.name, "status": "unknown"}
        runs.append(metadata)
    return runs
