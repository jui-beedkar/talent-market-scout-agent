"""Typed shared state schema for the Talent Market Scout LangGraph workflow."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from app.schemas import (
    ClarityAssessment,
    ConfidenceLevel,
    HiringRequest,
    HiringOutlook,
    JobPosting,
    MarketAnalytics,
    MarketBrief,
    SearchPlan,
)


class _AgentRequiredInput(TypedDict):
    """Required entry key when invoking the workflow."""

    hiring_request: HiringRequest


class AgentState(_AgentRequiredInput, total=False):
    """Explicit shared state passed between LangGraph nodes.

    Note: `messages` must declare `Annotated[..., add_messages]` at the top level
    (not nested inside `NotRequired[...]`) so LangGraph 0.4 registers the
    `add_messages` reducer instead of overwriting `messages` as a LastValue channel.
    """

    clarity_assessment: ClarityAssessment | None
    clarification_answers: dict[str, str] | list[str] | str | None
    search_plan: SearchPlan | None
    messages: Annotated[list[AnyMessage], add_messages]
    postings: list[JobPosting]
    search_attempts: int
    errors: list[str]
    final_brief: MarketBrief | None
    # Milestone 3 analysis outputs (populated by the analysis/report nodes).
    market_analytics: MarketAnalytics | None
    llm_skills: dict[str, list[str]] | None
    confidence_level: ConfidenceLevel | None
    confidence_reason: str | None
    hiring_outlook: HiringOutlook | None
    # Run tracking: unique run ID for per-run output directories.
    run_id: str | None
    # Internal workflow tracking fields for tool-loop safety and provenance.
    tool_iterations: int
    source_metadata: list[dict[str, Any]]
    processed_tool_call_ids: list[str]
    run_notes: list[str]
