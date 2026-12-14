"""Backend integration layer for the Streamlit UI.

Wraps the existing compiled LangGraph workflow so the UI can:
- Start a market analysis on a fresh thread.
- Detect LangGraph interrupts and surface clarification questions.
- Resume the same thread with ``Command(resume=...)``.
- Read saved run artifacts from the filesystem for history and reports.

No business logic is duplicated here; all analytics, reporting, and graph
execution are delegated to the existing backend modules.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import streamlit as st
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.config import get_settings
from app.graph.workflow import build_graph
from app.schemas import HiringRequest
from app.analysis.output_writer import DEFAULT_RUNS_ROOT, list_runs

# Workflow stages mapped to graph nodes, in execution order.
STAGES: list[tuple[str, str]] = [
    ("intake_clarity", "Understanding hiring request"),
    ("clarify", "Checking request clarity"),
    ("plan_search", "Planning job search"),
    ("fetch_agent", "Retrieving job postings"),
    ("process_results", "Normalizing and deduplicating results"),
    ("analyze_market", "Analyzing market data"),
    ("generate_brief", "Generating market brief"),
]

STAGE_LABELS = {node: label for node, label in STAGES}


def _new_thread_id() -> str:
    return uuid.uuid4().hex


def _get_graph():
    """Return the compiled graph and its checkpointer, reusing one per session.

    The SAME graph/checkpointer must be used across invoke and resume so the
    thread checkpoint is preserved (LangGraph interrupt / Command(resume=...)).
    Stored in Streamlit session state so it survives reruns.
    """
    if "_tm_graph" not in st.session_state:
        checkpointer = MemorySaver()
        graph = build_graph(checkpointer=checkpointer, min_postings=2, max_retries=2)
        st.session_state._tm_graph = graph
        st.session_state._tm_checkpointer = checkpointer
    return st.session_state._tm_graph, st.session_state._tm_checkpointer


def get_registered_providers() -> list[str]:
    """Return provider names registered in the backend, safe to call at UI load."""
    try:
        from app.providers.registry import get_default_registry

        registry = get_default_registry()
        return registry.list_providers()
    except Exception:  # pragma: no cover - defensive
        return ["youth4work"]


def start_analysis(
    *,
    role: str,
    location: str,
    seniority: str | None = None,
    work_mode: str = "unspecified",
    currency: str | None = None,
    target_postings: int = 50,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """Start (or resume) a market analysis run.

    Provider selection is not a parameter: every eligible registered provider that
    covers the resolved market is always queried. Only the LangGraph workflow
    decides fan-out, so the UI cannot narrow it.

    Returns a dict describing the outcome:
        {"status": "complete", "state": {...}}
        {"status": "clarifying", "interrupt_payload": {...}, "state": {...}}
        {"status": "error", "message": "..."}
    """
    settings = get_settings()
    safe = settings.redact_secrets

    if thread_id is None:
        thread_id = _new_thread_id()

    graph, _checkpointer = _get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    request = HiringRequest(
        role=role,
        location=location,
        seniority=seniority or None,
        work_mode=work_mode,
        preferred_currency=currency or None,
        target_postings=target_postings,
    )

    try:
        state = graph.invoke(
            {"hiring_request": request},
            config=config,
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "message": safe(str(exc)),
            "thread_id": thread_id,
        }

    if "__interrupt__" in state:
        interrupt_value = state["__interrupt__"][0].value
        return {
            "status": "clarifying",
            "thread_id": thread_id,
            "interrupt_payload": interrupt_value,
            "state": state,
        }

    return {
        "status": "complete",
        "thread_id": thread_id,
        "state": state,
    }


def resume_analysis(
    *,
    thread_id: str,
    answers: dict[str, str],
) -> dict[str, Any]:
    """Resume an interrupted analysis on the same thread."""
    settings = get_settings()
    safe = settings.redact_secrets

    graph, _checkpointer = _get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    try:
        state = graph.invoke(Command(resume=answers), config=config)
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "message": safe(str(exc)),
            "thread_id": thread_id,
        }

    if "__interrupt__" in state:
        interrupt_value = state["__interrupt__"][0].value
        return {
            "status": "clarifying",
            "thread_id": thread_id,
            "interrupt_payload": interrupt_value,
            "state": state,
        }

    return {
        "status": "complete",
        "thread_id": thread_id,
        "state": state,
    }


def state_stage(state: dict[str, Any]) -> str:
    """Return a human-readable latest stage derived from actual backend state."""
    if state.get("final_brief") is not None:
        return STAGE_LABELS["generate_brief"]
    if state.get("market_analytics") is not None:
        return STAGE_LABELS["analyze_market"]
    if state.get("search_plan") is not None and state.get("postings") is not None:
        return STAGE_LABELS["process_results"]
    if state.get("search_plan") is not None:
        return STAGE_LABELS["plan_search"]
    if state.get("clarity_assessment") is not None:
        return STAGE_LABELS["clarify"]
    return STAGE_LABELS["intake_clarity"]


def completed_stages(state: dict[str, Any]) -> list[str]:
    """Return the list of stage labels actually reached, in order, from state."""
    reached: list[str] = []
    if state.get("clarity_assessment") is not None:
        reached.append(STAGE_LABELS["intake_clarity"])
        reached.append(STAGE_LABELS["clarify"])
    if state.get("search_plan") is not None:
        reached.append(STAGE_LABELS["plan_search"])
    if state.get("postings"):
        reached.append(STAGE_LABELS["fetch_agent"])
        reached.append(STAGE_LABELS["process_results"])
    if state.get("market_analytics") is not None:
        reached.append(STAGE_LABELS["analyze_market"])
    if state.get("final_brief") is not None:
        reached.append(STAGE_LABELS["generate_brief"])
    return reached


def run_artifacts_dir(run_id: str) -> Path:
    return DEFAULT_RUNS_ROOT / run_id


def list_saved_runs() -> list[dict[str, Any]]:
    """List all saved run directories (newest first)."""
    return list_runs(DEFAULT_RUNS_ROOT)


def get_run_artifacts(run_id: str) -> dict[str, Any] | None:
    """Load brief, analytics, postings, and metadata for a saved run."""
    directory = run_artifacts_dir(run_id)
    if not directory.is_dir():
        return None

    def _load(name: str) -> Any | None:
        path = directory / name
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    return {
        "run_id": run_id,
        "metadata": _load("run_metadata.json"),
        "brief": _load("brief.json"),
        "analytics": _load("analytics.json"),
        "postings": _load("postings.json"),
        "transcript": _load("transcript.json"),
    }


def artifact_bytes(run_id: str, artifact: str) -> bytes | None:
    """Return raw bytes for a downloadable artifact, or None if missing."""
    path = run_artifacts_dir(run_id) / artifact
    if not path.exists():
        return None
    return path.read_bytes()
