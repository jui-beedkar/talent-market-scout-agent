"""Live integration demonstration of Milestone 2 LangGraph workflow.

Runs two real flows using Gemini (configured in .env) and Youth4workProvider:
A. Clear request: Data Analyst in Bangalore (skips interrupt()).
B. Ambiguous request: Engineer in Texas (pauses via interrupt(), resumes on same thread_id).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import configure_logging, get_settings  # noqa: E402
from app.graph.workflow import build_graph  # noqa: E402
from app.schemas import HiringRequest  # noqa: E402


def _print_summary(label: str, state: dict) -> None:
    print(f"\n=== {label} ===")
    assessment = state.get("clarity_assessment")
    if assessment:
        print(f"Clarity: is_clear={assessment.is_clear} | reasoning={assessment.reasoning}")
        if assessment.clarifying_questions:
            print(f"Questions generated: {assessment.clarifying_questions}")
    if state.get("clarification_answers") is not None:
        print(f"Clarification answers: {state['clarification_answers']}")
    plan = state.get("search_plan")
    if plan:
        print(
            f"SearchPlan: role={plan.primary_role!r}, location={plan.location_query!r}, "
            f"country={(plan.country_code or 'unresolved').upper()!r}, broadening_notes={plan.broadening_notes}"
        )
    print(f"Search attempts: {state.get('search_attempts')}")
    print(f"Errors: {state.get('errors')}")
    print(f"Run notes: {state.get('run_notes')}")
    print(f"Source metadata: {json.dumps(state.get('source_metadata', []), indent=2)}")
    postings = state.get("postings") or []
    print(f"Normalized postings retrieved: {len(postings)}")
    for posting in postings:
        print(
            f"  - [{posting.posting_id}] {posting.title} | {posting.company} | "
            f"{posting.location} | skills={posting.skills} | url={posting.url}"
        )


def main() -> int:
    configure_logging()
    settings = get_settings()
    print(f"Running Milestone 2 live demo with GEMINI_MODEL={settings.gemini_model}")

    # Use min_postings=2 for the live demo so the verified 2-posting Bangalore query
    # demonstrates the single-pass clear path without triggering extra API retries.
    graph = build_graph(
        checkpointer=MemorySaver(),
        settings=settings,
        min_postings=2,
        max_retries=2,
    )

    # Flow A: Clear request (Data Analyst, Bangalore)
    clear_config = {"configurable": {"thread_id": "live-clear-data-analyst"}}
    clear_result = graph.invoke(
        {"hiring_request": HiringRequest(role="Data Analyst", location="Bangalore")},
        config=clear_config,
    )
    if "__interrupt__" in clear_result:
        print("[FAIL] Flow A unexpectedly interrupted on a clear request.")
        return 1
    _print_summary("Flow A: Clear Request (Data Analyst, Bangalore)", clear_result)

    # Flow B: Ambiguous request (Engineer, Texas) -> interrupt -> Command(resume=...)
    ambiguous_config = {"configurable": {"thread_id": "live-ambiguous-engineer"}}
    paused_result = graph.invoke(
        {"hiring_request": HiringRequest(role="Engineer", location="Texas")},
        config=ambiguous_config,
    )
    if "__interrupt__" not in paused_result:
        print("[FAIL] Flow B did not pause via interrupt() on ambiguous request.")
        return 1

    interrupt_value = paused_result["__interrupt__"][0].value
    print("\n=== Flow B: Paused at interrupt() ===")
    print(f"Questions shown to user: {interrupt_value.get('questions')}")

    resume_answers = {
        "discipline": "Software Engineer",
        "city": "Austin",
    }
    print(f"Resuming same thread_id='live-ambiguous-engineer' with answers={resume_answers}")
    resumed_result = graph.invoke(Command(resume=resume_answers), config=ambiguous_config)
    if "__interrupt__" in resumed_result:
        print("[FAIL] Flow B unexpectedly paused a second time.")
        return 1
    _print_summary("Flow B: Resumed Result (Engineer, Texas -> Software Engineer, Austin)", resumed_result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
