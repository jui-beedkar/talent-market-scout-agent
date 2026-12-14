"""Talent Market Scout FastAPI backend layer.

Exposes the existing LangGraph agent as an HTTP API without duplicating
business logic. The compiled graph, its checkpointer, and the active run
registry live in the backend process for the lifetime of the server so that
LangGraph interrupt() / Command(resume=...) works across HTTP requests.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.config import get_settings, configure_logging
from app.graph.workflow import build_graph
from app.schemas import HiringRequest
from app.analysis.output_writer import (
    DEFAULT_RUNS_ROOT,
    list_runs,
    load_run_metadata,
    run_dir,
)

configure_logging()
settings = get_settings()

# ---------------------------------------------------------------------------
# Singleton compiled graph + checkpointer (kept alive for the server process).
# ---------------------------------------------------------------------------

_graph_lock = threading.Lock()


def get_graph():
    """Return the compiled graph, building it once on first access."""
    global _graph
    if "_graph" not in globals() or _graph is None:
        _graph = build_graph(
            checkpointer=MemorySaver(),
            settings=settings,
            min_postings=2,
            max_retries=2,
        )
    return _graph


_graph = get_graph()


# ---------------------------------------------------------------------------
# In-memory run registry (mirrors the Streamlit session-state pattern).
# ---------------------------------------------------------------------------

RUN_INDEX_PATH = Path("output") / "run_index.json"


class _RunRecord(BaseModel):
    thread_id: str
    status: str = "running"  # running | clarifying | complete | error
    internal_run_id: str | None = None  # graph-generated run_id (artifact dir)
    interrupt_payload: dict[str, Any] | None = None
    state_snapshot: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


runs: dict[str, _RunRecord] = {}


def _load_run_index() -> None:
    """Hydrate in-memory registry from disk so resume survives process restarts."""
    if not RUN_INDEX_PATH.exists():
        return
    try:
        data = json.loads(RUN_INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for thread_id, record in (data or {}).items():
        runs[thread_id] = _RunRecord(**record)


def _save_run_index() -> None:
    """Persist thread_id -> run metadata for restart resilience."""
    RUN_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {tid: r.model_dump(mode="json") for tid, r in runs.items()}
    RUN_INDEX_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


_load_run_index()


# ---------------------------------------------------------------------------
# Graph execution helper (runs in a worker thread; blocks the event loop only
# briefly via anyio.to_thread). LangGraph checkpointer state is shared.
# ---------------------------------------------------------------------------


def _execute_graph(thread_id: str, request: HiringRequest) -> None:
    """Execute the graph on the given thread and update the run record."""
    record = runs[thread_id]
    config = {"configurable": {"thread_id": thread_id}}
    try:
        with _graph_lock:
            state = get_graph().invoke({"hiring_request": request}, config=config)
    except Exception as exc:  # noqa: BLE001
        safe_err = settings.redact_secrets(str(exc))
        record.status = "error"
        record.error = safe_err
        record.updated_at = datetime.now(timezone.utc).isoformat()
        _save_run_index()
        return

    record.state_snapshot = _serialize_state(state)
    record.updated_at = datetime.now(timezone.utc).isoformat()

    if "__interrupt__" in state:
        record.status = "clarifying"
        record.interrupt_payload = state["__interrupt__"][0].value
    else:
        record.status = "complete"
        record.internal_run_id = state.get("run_id")

    _save_run_index()


def _serialize_state(state: dict[str, Any]) -> dict[str, Any]:
    """Convert graph state (Pydantic models, messages, datetimes) to JSON."""
    serializable: dict[str, Any] = {}
    for key, value in state.items():
        if key == "messages":
            serializable[key] = [
                {
                    "type": getattr(msg, "type", type(msg).__name__),
                    "content": getattr(msg, "content", ""),
                    "tool_calls": getattr(msg, "tool_calls", None) or None,
                    "tool_call_id": getattr(msg, "tool_call_id", None),
                }
                for msg in value
            ]
        elif hasattr(value, "model_dump"):
            serializable[key] = value.model_dump(mode="json")
        elif isinstance(value, list):
            serializable[key] = [
                item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                for item in value
            ]
        elif isinstance(value, datetime):
            serializable[key] = value.isoformat()
        else:
            serializable[key] = value
    return serializable


# ---------------------------------------------------------------------------
# API request/response schemas.
# ---------------------------------------------------------------------------

class AnalysisStartRequest(BaseModel):
    """Analysis start payload.

    Provider selection is intentionally absent: every eligible registered provider
    is always queried for the resolved market. Unknown fields (including a legacy
    ``provider`` value sent by older clients) are ignored rather than rejected.
    """

    role: str = Field(min_length=1, description="Target job title or role.")
    location: str = Field(min_length=1, description="Target city, state, or country.")
    seniority: str | None = Field(default=None)
    work_mode: str = Field(default="unspecified")
    currency: str | None = Field(default=None, max_length=3)
    target_postings: int = Field(default=50, ge=5, le=500)


class AnalysisStartResponse(BaseModel):
    run_id: str  # thread_id for this analysis
    status: str  # running | clarifying | complete | error
    internal_run_id: str | None = None
    interrupt_payload: dict[str, Any] | None = None
    error: str | None = None


class ResumeRequest(BaseModel):
    answers: dict[str, str]


class AnalysisResponse(BaseModel):
    run_id: str
    status: str
    internal_run_id: str | None = None
    stage: str | None = None
    stages: list[str] = Field(default_factory=list)
    interrupt_payload: dict[str, Any] | None = None
    error: str | None = None
    postings_count: int = 0
    confidence_level: str | None = None
    hiring_outlook: dict[str, Any] | None = None


class RunSummary(BaseModel):
    run_id: str
    status: str
    role: str | None = None
    location: str | None = None
    total_postings: int = 0
    generated_at: str | None = None


class DashboardMetrics(BaseModel):
    total_runs: int = 0
    completed_analyses: int = 0  # completed runs that retrieved postings
    total_postings: int = 0
    markets_analyzed: int = 0  # distinct (role, location) with postings
    zero_posting_runs: int = 0
    failed_runs: int = 0
    latest_analysis_date: str | None = None


# ---------------------------------------------------------------------------
# Stage labels mirroring the Streamlit service layer (actual graph nodes).
# ---------------------------------------------------------------------------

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


def _state_stages(state: dict[str, Any] | None) -> list[str]:
    """Derive reached stages from actual backend state (never simulated)."""
    if not state:
        return []
    reached: list[str] = []
    if state.get("clarity_assessment") is not None:
        reached.append(STAGE_LABELS["intake_clarity"])
        reached.append(STAGE_LABELS["clarify"])
    if state.get("search_plan") is not None:
        reached.append(STAGE_LABELS["plan_search"])
    # Retrieval and deduplication are reported as reached whenever a search was
    # actually attempted, even if it returned zero postings. A zero-posting run
    # is a completed market finding, not a skipped step.
    fetch_attempted = bool(state.get("postings")) or int(state.get("search_attempts") or 0) > 0
    if fetch_attempted:
        reached.append(STAGE_LABELS["fetch_agent"])
        reached.append(STAGE_LABELS["process_results"])
    if state.get("market_analytics") is not None:
        reached.append(STAGE_LABELS["analyze_market"])
    if state.get("final_brief") is not None:
        reached.append(STAGE_LABELS["generate_brief"])
    return reached


def _state_stage(state: dict[str, Any] | None) -> str | None:
    reached = _state_stages(state)
    return reached[-1] if reached else None


def _postings_count(state: dict[str, Any] | None) -> int:
    if not state:
        return 0
    postings = state.get("postings") or []
    if postings:
        return len(postings)
    analytics = state.get("market_analytics")
    if analytics and hasattr(analytics, "total_postings"):
        return int(analytics.total_postings)
    return 0


# ---------------------------------------------------------------------------
# FastAPI application.
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Talent Market Scout API",
    description="HTTP API for the LangGraph-powered talent market analysis agent.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
@app.get("/health")
def health() -> dict[str, str]:
    """Health check endpoint for frontend connectivity monitoring."""
    return {"status": "ok"}


@app.post("/api/analyses", response_model=AnalysisStartResponse)
def start_analysis(payload: AnalysisStartRequest) -> Any:
    """Start a market analysis on a fresh LangGraph thread.

    The graph runs in a background thread. When it reaches a LangGraph
    interrupt() (clarification required), the response status is "clarifying"
    and the interrupt payload carries the agent's actual questions. When it
    completes, status is "complete" with the artifact run_id.
    """
    thread_id = uuid.uuid4().hex
    request = HiringRequest(
        role=payload.role.strip(),
        location=payload.location.strip(),
        seniority=payload.seniority.strip() if payload.seniority else None,
        work_mode=payload.work_mode,
        preferred_currency=payload.currency.strip().upper() if payload.currency else None,
        target_postings=payload.target_postings,
    )
    record = _RunRecord(thread_id=thread_id, status="running")
    runs[thread_id] = record
    _save_run_index()

    def _target() -> None:
        _execute_graph(thread_id, request)

    thread = threading.Thread(target=_target, name=f"graph-{thread_id[:8]}", daemon=True)
    thread.start()

    return AnalysisStartResponse(
        run_id=thread_id,
        status="running",
    )


def _resolve_internal_run_id(run_id: str) -> str | None:
    """Resolve the external run handle (thread_id) to the artifact directory run_id."""
    record = runs.get(run_id)
    if record is not None and record.internal_run_id:
        return record.internal_run_id
    return None


@app.post("/api/analyses/{run_id}/resume", response_model=AnalysisStartResponse)
def resume_analysis(run_id: str, payload: ResumeRequest) -> Any:
    """Resume an interrupted LangGraph thread with Command(resume=...)."""
    record = runs.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Analysis '{run_id}' not found.")
    if record.status not in ("clarifying", "error") and record.status != "running":
        # Allow resume primarily from clarifying; treat other states gracefully.
        pass

    config = {"configurable": {"thread_id": run_id}}
    try:
        with _graph_lock:
            state = get_graph().invoke(Command(resume=payload.answers), config=config)
    except Exception as exc:  # noqa: BLE001
        safe_err = settings.redact_secrets(str(exc))
        record.status = "error"
        record.error = safe_err
        record.updated_at = datetime.now(timezone.utc).isoformat()
        _save_run_index()
        return AnalysisStartResponse(
            run_id=run_id,
            status="error",
            error=safe_err,
        )

    record.state_snapshot = _serialize_state(state)
    record.updated_at = datetime.now(timezone.utc).isoformat()

    if "__interrupt__" in state:
        record.status = "clarifying"
        record.interrupt_payload = state["__interrupt__"][0].value
    else:
        record.status = "complete"
        record.internal_run_id = state.get("run_id")

    _save_run_index()
    return AnalysisStartResponse(
        run_id=run_id,
        status=record.status,
        internal_run_id=record.internal_run_id,
        interrupt_payload=record.interrupt_payload,
    )


@app.get("/api/analyses/{run_id}", response_model=AnalysisResponse)
def get_analysis(run_id: str) -> Any:
    """Return the current status and derived progress stages for an analysis."""
    record = runs.get(run_id)
    if record is None:
        # Fall back to disk metadata for runs started before this process.
        metadata = load_run_metadata(run_id)
        if metadata is None:
            raise HTTPException(status_code=404, detail=f"Analysis '{run_id}' not found.")
        return AnalysisResponse(
            run_id=run_id,
            status=metadata.get("status", "unknown"),
            internal_run_id=run_id,
            postings_count=int(metadata.get("total_postings") or 0),
        )
    state = record.state_snapshot
    return AnalysisResponse(
        run_id=run_id,
        status=record.status,
        internal_run_id=record.internal_run_id,
        stage=_state_stage(state),
        stages=_state_stages(state),
        interrupt_payload=record.interrupt_payload,
        error=record.error,
        postings_count=_postings_count(state),
        confidence_level=(
            state.get("confidence_level") if isinstance(state, dict) else None
        ),
        hiring_outlook=(
            state.get("hiring_outlook") if isinstance(state, dict) else None
        ),
    )


@app.get("/api/analyses", response_model=list[RunSummary])
def list_analyses() -> Any:
    """List saved run directories with metadata (newest first)."""
    summaries: list[RunSummary] = []
    for metadata in list_runs(DEFAULT_RUNS_ROOT):
        summaries.append(
            RunSummary(
                run_id=metadata.get("run_id", ""),
                status=metadata.get("status", "unknown"),
                role=metadata.get("role"),
                location=metadata.get("location"),
                total_postings=int(metadata.get("total_postings") or 0),
                generated_at=metadata.get("generated_at"),
            )
        )
    return summaries


@app.get("/api/analyses/{run_id}/report")
def get_report(run_id: str) -> Any:
    """Return the saved MarketBrief (brief.json) for a completed run.

    ``run_id`` is the external thread handle; the artifact directory uses the
    graph-generated internal run_id which we resolve when available.
    """
    internal_id = _resolve_internal_run_id(run_id) or run_id
    directory = run_dir(internal_id, DEFAULT_RUNS_ROOT)
    brief_path = directory / "brief.json"
    if not brief_path.exists():
        raise HTTPException(
            status_code=404, detail=f"Report for run '{run_id}' not found."
        )
    try:
        return json.loads(brief_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=f"Invalid report JSON: {exc}")


@app.get("/api/analyses/{run_id}/postings")
def get_postings(run_id: str) -> Any:
    """Return the normalized, deduplicated postings for a run."""
    internal_id = _resolve_internal_run_id(run_id) or run_id
    directory = run_dir(internal_id, DEFAULT_RUNS_ROOT)
    postings_path = directory / "postings.json"
    if not postings_path.exists():
        raise HTTPException(
            status_code=404, detail=f"Postings for run '{run_id}' not found."
        )
    try:
        return json.loads(postings_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=f"Invalid postings JSON: {exc}")


@app.get("/api/analyses/{run_id}/analytics")
def get_analytics(run_id: str) -> Any:
    """Return the deterministic market analytics for a run."""
    internal_id = _resolve_internal_run_id(run_id) or run_id
    directory = run_dir(internal_id, DEFAULT_RUNS_ROOT)
    analytics_path = directory / "analytics.json"
    if not analytics_path.exists():
        raise HTTPException(
            status_code=404, detail=f"Analytics for run '{run_id}' not found."
        )
    try:
        return json.loads(analytics_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=f"Invalid analytics JSON: {exc}")


@app.get("/api/dashboard/metrics", response_model=DashboardMetrics)
def dashboard_metrics() -> Any:
    """Dashboard metrics computed strictly from actual run artifacts.

    Counting methodology:
      - completed_analyses: runs with status == 'completed' AND total_postings > 0.
      - total_postings: sum of postings across completed_analyses.
      - markets_analyzed: distinct (role, location) pairs across completed_analyses
        (repeated runs of the same market are counted once).
      - zero_posting_runs: completed runs that retrieved no postings. These are
        valid analyses that produced a report explaining the coverage limitation;
        they are excluded from headline metrics and presented separately.
      - failed_runs: runs with any status other than 'completed'.
    """
    runs_list = list_runs(DEFAULT_RUNS_ROOT)

    completed_with_postings = [
        r for r in runs_list
        if r.get("status") == "completed" and int(r.get("total_postings") or 0) > 0
    ]
    zero_posting = [
        r for r in runs_list
        if r.get("status") == "completed" and int(r.get("total_postings") or 0) == 0
    ]
    failed = [
        r for r in runs_list
        if r.get("status") != "completed"
    ]

    total_postings = sum(int(r.get("total_postings") or 0) for r in completed_with_postings)
    markets = {
        (str(r.get("role") or "").strip().lower(), str(r.get("location") or "").strip().lower())
        for r in completed_with_postings
    }

    latest_date: str | None = None
    for r in runs_list:
        if r.get("status") != "completed":
            continue
        stamp = r.get("generated_at") or ""
        if stamp and (latest_date is None or stamp > latest_date):
            latest_date = stamp

    return DashboardMetrics(
        total_runs=len(runs_list),
        completed_analyses=len(completed_with_postings),
        total_postings=total_postings,
        markets_analyzed=len(markets),
        zero_posting_runs=len(zero_posting),
        failed_runs=len(failed),
        latest_analysis_date=latest_date,
    )
