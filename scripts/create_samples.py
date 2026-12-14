"""Create genuine sample runs for Milestone 4 assessment submission.

Runs two real flows using the live LangGraph workflow, Gemini, and Youth4work API:
- Sample A (clear_request): Data Analyst in Bangalore - skips clarification.
- Sample B (ambiguous_request): Engineer in Texas -> pauses -> resumes with
  Software Engineer, Austin -> reports Youth4work US coverage limitation.

Artifacts are copied from output/runs/<run_id>/ to samples/<sample_name>/.
"""

from __future__ import annotations

import shutil
import sys
import uuid
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import configure_logging, get_settings  # noqa: E402
from app.graph.workflow import build_graph  # noqa: E402
from app.schemas import HiringRequest  # noqa: E402
from app.analysis.output_writer import run_dir  # noqa: E402

SAMPLES_ROOT = PROJECT_ROOT / "samples"


def _copy_run_artifacts(run_id: str, dest_dir: Path) -> None:
    """Copy all artifacts from output/runs/<run_id>/ to dest_dir."""
    src = run_dir(run_id)
    if not src.exists():
        print(f"[WARN] Run directory {src} does not exist; skipping copy.")
        return
    dest_dir.mkdir(parents=True, exist_ok=True)
    for artifact in ["transcript.json", "postings.json", "analytics.json", "brief.json", "brief.md", "run_metadata.json"]:
        src_file = src / artifact
        if src_file.exists():
            shutil.copy2(src_file, dest_dir / artifact)
            print(f"  Copied {artifact} -> {dest_dir / artifact}")


def _run_flow_and_get_run_id(
    *,
    role: str,
    location: str,
    resume_answers: dict[str, str] | None = None,
    min_postings: int = 2,
    max_retries: int = 2,
    thread_id: str | None = None,
) -> str:
    """Run the graph and return the run_id from final state."""
    settings = get_settings()
    graph = build_graph(
        checkpointer=MemorySaver(),
        settings=settings,
        min_postings=min_postings,
        max_retries=max_retries,
    )
    if thread_id is None:
        thread_id = uuid.uuid4().hex
    config = {"configurable": {"thread_id": thread_id}}

    state = graph.invoke(
        {"hiring_request": HiringRequest(role=role, location=location)},
        config=config,
    )

    # Handle interrupt/resume if needed.
    if "__interrupt__" in state:
        interrupt_value = state["__interrupt__"][0].value
        print("\n=== Paused for clarification ===")
        print(f"Questions: {interrupt_value.get('questions')}")
        if resume_answers is None:
            raise RuntimeError("Graph interrupted but no resume answers provided.")
        print(f"Resuming with answers: {resume_answers}")
        state = graph.invoke(Command(resume=resume_answers), config=config)

    run_id = state.get("run_id")
    if not run_id:
        raise RuntimeError("No run_id in final state.")
    return run_id


def main() -> int:
    configure_logging()
    settings = get_settings()
    print(f"Creating sample runs with GEMINI_MODEL={settings.gemini_model}")

    # --- Sample A: Clear request (Data Analyst, Bangalore) ------------------
    print("\n=== Sample A: Clear Request (Data Analyst, Bangalore) ===")
    try:
        run_id_a = _run_flow_and_get_run_id(
            role="Data Analyst",
            location="Bangalore",
            min_postings=2,
            max_retries=2,
        )
        print(f"Sample A run_id: {run_id_a}")
        _copy_run_artifacts(run_id_a, SAMPLES_ROOT / "clear_request")
    except Exception as exc:  # noqa: BLE001
        settings = get_settings()
        print(f"[FAIL] Sample A failed: {settings.redact_secrets(str(exc))}")
        return 1

    # --- Sample B: Ambiguous request (Engineer, Texas -> resume) -----------
    print("\n=== Sample B: Ambiguous Request (Engineer, Texas -> Software Engineer, Austin) ===")
    try:
        run_id_b = _run_flow_and_get_run_id(
            role="Engineer",
            location="Texas",
            resume_answers={"discipline": "Software Engineer", "city": "Austin"},
            min_postings=5,
            max_retries=2,
        )
        print(f"Sample B run_id: {run_id_b}")
        _copy_run_artifacts(run_id_b, SAMPLES_ROOT / "ambiguous_request")
    except Exception as exc:  # noqa: BLE001
        settings = get_settings()
        print(f"[FAIL] Sample B failed: {settings.redact_secrets(str(exc))}")
        return 1

    print("\n=== Sample runs complete ===")
    print(f"Sample A: {SAMPLES_ROOT / 'clear_request'}")
    print(f"Sample B: {SAMPLES_ROOT / 'ambiguous_request'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
