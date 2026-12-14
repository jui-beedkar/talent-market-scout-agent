"""Command-line interface for the Talent Market Scout agent (Milestone 4).

Provides a Typer-based CLI that reuses the existing LangGraph workflow.
Supports clear requests (skipping clarification) and ambiguous requests
(pausing for human input via interrupt()/Command(resume=...)).
"""

from __future__ import annotations

from typing import Annotated, Any

import typer
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.config import configure_logging, get_settings
from app.graph.workflow import build_graph
from app.schemas import HiringRequest

app = typer.Typer(
    name="talent-market-scout",
    help="Talent Market Scout - LangGraph-powered hiring market analysis agent.",
    no_args_is_help=True,
)


def _display_interrupt_questions(interrupt_value: dict[str, Any]) -> None:
    """Display clarification questions from a graph interrupt."""
    print("\n=== Clarification Required ===")
    print(f"Role: {interrupt_value.get('role')}")
    print(f"Location: {interrupt_value.get('location')}")
    ambiguities = interrupt_value.get("ambiguities") or []
    if ambiguities:
        print("\nAmbiguities detected:")
        for idx, amb in enumerate(ambiguities, 1):
            print(f"  {idx}. {amb}")
    questions = interrupt_value.get("questions") or []
    if questions:
        print("\nPlease answer the following questions:")
        for idx, q in enumerate(questions, 1):
            print(f"  {idx}. {q}")


def _collect_answers(questions: list[str]) -> dict[str, str]:
    """Collect clarification answers from the user via the terminal."""
    answers: dict[str, str] = {}
    for idx, question in enumerate(questions, 1):
        # Derive a sensible key from the question text.
        key = f"answer_{idx}"
        # Try to extract a field name hint (e.g., "Which discipline?" -> discipline).
        q_lower = question.lower()
        if "discipline" in q_lower or "role" in q_lower:
            key = "discipline"
        elif "city" in q_lower or "location" in q_lower or "where" in q_lower:
            key = "city"
        elif "seniority" in q_lower or "level" in q_lower:
            key = "seniority"
        elif "work mode" in q_lower or "arrangement" in q_lower:
            key = "work_mode"
        value = typer.prompt(f"  {question}", default="")
        if value.strip():
            answers[key] = value.strip()
    return answers


def _print_progress(label: str, state: dict[str, Any]) -> None:
    """Print a concise progress summary from graph state."""
    print(f"\n[{label}]")
    assessment = state.get("clarity_assessment")
    if assessment:
        print(f"  Clarity: is_clear={assessment.is_clear} | {assessment.reasoning}")
    plan = state.get("search_plan")
    if plan:
        print(
            f"  Search plan: role={plan.primary_role!r}, "
            f"location={plan.location_query!r}, country={(plan.country_code or 'unresolved').upper()}"
        )
    print(f"  Search attempts: {state.get('search_attempts')}")
    postings = state.get("postings") or []
    print(f"  Postings retrieved: {len(postings)}")
    errors = state.get("errors") or []
    if errors:
        print(f"  Errors ({len(errors)}):")
        for err in errors[:5]:
            print(f"    - {err}")
    run_notes = state.get("run_notes") or []
    if run_notes:
        print(f"  Run notes ({len(run_notes)}):")
        for note in run_notes[-3:]:
            print(f"    - {note}")


def _print_brief(brief: Any) -> None:
    """Print the final brief to the terminal."""
    print("\n" + "=" * 60)
    print("FINAL TALENT MARKET BRIEF")
    print("=" * 60)
    print(f"Role: {brief.role}")
    print(f"Location: {brief.location}")
    print(f"\nExecutive Summary:\n{brief.summary}")
    print("\nInsights:")
    for insight in brief.insights:
        print(
            f"  - {insight.statement} "
            f"(confidence: {insight.confidence}, postings: {insight.posting_count})"
        )
        print(f"    Evidence: {insight.evidence_note}")
    print(f"\nHiring Outlook: {brief.hiring_outlook.label}")
    print(f"Reason: {brief.hiring_outlook.reason}")
    print("\nRecommendations:")
    print(f"  Suggested title: {brief.recommendations.suggested_title}")
    print(f"  Salary band guidance: {brief.recommendations.salary_band_guidance}")
    if brief.recommendations.lead_skills:
        print(f"  Lead skills: {', '.join(brief.recommendations.lead_skills)}")
    print("\nRun notes:")
    for note in brief.run_notes:
        print(f"  - {note}")
    print("=" * 60)


def _run_workflow(
    *,
    role: str,
    location: str,
    seniority: str | None = None,
    work_mode: str = "unspecified",
    currency: str | None = None,
    provider: str = "youth4work",
    target_postings: int = 50,
    min_postings: int = 2,
    max_retries: int = 2,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """Run the LangGraph workflow interactively, handling interrupt/resume.

    Returns the final graph state.
    """
    settings = get_settings()
    configure_logging(settings.log_level)

    graph = build_graph(
        checkpointer=MemorySaver(),
        settings=settings,
        min_postings=min_postings,
        max_retries=max_retries,
    )

    if thread_id is None:
        import uuid

        thread_id = uuid.uuid4().hex

    config = {"configurable": {"thread_id": thread_id}}

    request = HiringRequest(
        role=role,
        location=location,
        seniority=seniority,
        work_mode=work_mode,
        preferred_currency=currency,
        target_postings=target_postings,
    )

    state = graph.invoke(
        {"hiring_request": request},
        config=config,
    )

    # Handle interrupt/resume loop.
    while "__interrupt__" in state:
        interrupt_value = state["__interrupt__"][0].value
        _display_interrupt_questions(interrupt_value)
        answers = _collect_answers(interrupt_value.get("questions") or [])
        if not answers:
            print("\nNo answers provided. Cannot resume without clarification.")
            return state
        print("\nResuming same thread with your answers...")
        state = graph.invoke(Command(resume=answers), config=config)

    return state


@app.command()
def run(
    role: Annotated[str, typer.Argument(help="Target job title or role.")] = "Data Analyst",
    location: Annotated[str, typer.Argument(help="Target city, state, or country.")] = "Bangalore",
    seniority: Annotated[str | None, typer.Option("--seniority", "-s", help="Optional seniority level.")] = None,
    work_mode: Annotated[str, typer.Option("--work-mode", "-m", help="Work arrangement (remote/hybrid/onsite).")] = "unspecified",
    currency: Annotated[str | None, typer.Option("--currency", "-c", help="3-letter ISO currency code (e.g. USD, INR).")] = None,
    provider: Annotated[str, typer.Option("--provider", "-p", help="Job provider name.")] = "youth4work",
    target_postings: Annotated[int, typer.Option("--target-postings", "-n", help="Target number of postings.")] = 50,
    min_postings: Annotated[int, typer.Option("--min-postings", help="Minimum postings threshold.")] = 2,
    max_retries: Annotated[int, typer.Option("--max-retries", help="Maximum search retries.")] = 2,
    thread_id: Annotated[str | None, typer.Option("--thread-id", help="Fixed thread ID for resume.")] = None,
) -> None:
    """Run a talent market scout analysis from start to finish.

    If the request is ambiguous, the graph will pause and prompt you for
    clarification answers. Provide them in the terminal to resume the same
    thread.
    """
    try:
        state = _run_workflow(
            role=role,
            location=location,
            seniority=seniority,
            work_mode=work_mode,
            currency=currency,
            provider=provider,
            target_postings=target_postings,
            min_postings=min_postings,
            max_retries=max_retries,
            thread_id=thread_id,
        )
    except Exception as exc:  # noqa: BLE001
        settings = get_settings()
        safe_err = settings.redact_secrets(str(exc))
        typer.echo(f"\n[ERROR] Workflow failed: {safe_err}", err=True)
        raise typer.Exit(code=1)

    errors = state.get("errors") or []
    if errors:
        print("\nWarnings/Errors encountered during run:")
        for err in errors:
            print(f"  - {err}")

    brief = state.get("final_brief")
    if brief is None:
        print("\nNo final brief was produced. The run may have been interrupted or failed.")
        run_id = state.get("run_id")
        if run_id:
            print(f"Run ID: {run_id}")
            print(f"Check output/runs/{run_id}/ for partial artifacts.")
        raise typer.Exit(code=1)

    _print_progress("Run complete", state)
    _print_brief(brief)

    run_id = state.get("run_id")
    if run_id:
        print(f"\nRun ID: {run_id}")
        print(f"Artifacts: output/runs/{run_id}/")
        print("  - transcript.json")
        print("  - postings.json")
        print("  - analytics.json")
        print("  - brief.json")
        print("  - brief.md")
        print("  - run_metadata.json")


@app.command()
def list_runs(
    runs_root: Annotated[str, typer.Option("--runs-root", help="Root directory for runs.")] = "output/runs",
) -> None:
    """List all previous run directories."""
    from app.analysis.output_writer import list_runs

    runs = list_runs(runs_root)
    if not runs:
        print("No runs found.")
        return
    print("\nPrevious runs (newest first):")
    print(f"{'Run ID':<32} {'Status':<12} {'Role':<25} {'Location':<20} {'Postings':<10}")
    print("-" * 100)
    for run in runs:
        print(
            f"{run.get('run_id', '?')[:32]:<32} "
            f"{run.get('status', '?'):<12} "
            f"{str(run.get('role', ''))[:25]:<25} "
            f"{str(run.get('location', ''))[:20]:<20} "
            f"{run.get('total_postings', 0):<10}"
        )


def main() -> None:
    """Entry point for the CLI."""
    app()


if __name__ == "__main__":
    main()
