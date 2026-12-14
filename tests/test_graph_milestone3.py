"""Graph integration tests for Milestone 3 analysis/report nodes."""

from __future__ import annotations

from typing import Any

import httpx
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.graph.workflow import build_graph
from app.providers.base import JobProvider, ProviderSearchQuery, ProviderSearchResult
from app.providers.registry import ProviderRegistry
from app.schemas import ClarityAssessment, HiringRequest


class _FakeStructuredRunnable:
    def __init__(self, handler) -> None:
        self._handler = handler

    def invoke(self, messages, **_kwargs):
        return self._handler(messages)


class _FakeBoundToolModel:
    def __init__(self, handler) -> None:
        self._handler = handler

    def invoke(self, messages, **_kwargs):
        return self._handler(messages)


class FakeWorkflowChatModel(BaseChatModel):
    clarity_fn: Any
    tool_agent_fn: Any
    unbound_fn: Any = None

    @property
    def _llm_type(self) -> str:
        return "fake-workflow-chat-model"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        msg = self.unbound_fn(messages) if self.unbound_fn is not None else AIMessage(content="done")
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def with_structured_output(self, schema, **kwargs):
        return _FakeStructuredRunnable(self.clarity_fn)

    def bind_tools(self, tools, **kwargs):
        return _FakeBoundToolModel(self.tool_agent_fn)


def _mock_registry(jobs_by_call):
    call_index = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal call_index
        idx = min(call_index, len(jobs_by_call) - 1)
        call_index += 1
        return httpx.Response(
            200,
            json={"jobs": jobs_by_call[idx], "page": 1, "pageSize": 20, "hasMore": False},
        )

    from app.providers.youth4work import Youth4workProvider

    provider = Youth4workProvider(client=httpx.Client(transport=httpx.MockTransport(handler)), max_retries=0)
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(provider)
    return registry


# ---------------------------------------------------------------------------
# Clear request: graph produces a final_brief
# ---------------------------------------------------------------------------

def test_graph_clear_request_produces_final_brief(monkeypatch) -> None:
    registry = _mock_registry(
        [
            [
                {"id": "y4w-1", "title": "Data Analyst", "company": "Acme", "city": "Bangalore", "skills": ["SQL", "Python"]},
                {"id": "y4w-2", "title": "Data Analyst", "company": "Beta", "city": "Bangalore", "skills": ["Python"]},
            ]
        ]
    )
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)
    # Avoid writing real files during the graph test.
    written = {}
    monkeypatch.setattr(
        "app.graph.nodes.write_run_artifacts",
        lambda **kwargs: written.setdefault("paths", kwargs),
    )

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Retrieved postings.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc-1",
                    "name": "search_jobs",
                    "args": {"query": "Data Analyst", "location": "Bangalore", "country": "in", "provider": "youth4work"},
                    "type": "tool_call",
                }
            ],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=tool_agent,
    )

    graph = build_graph(llm=fake_llm, checkpointer=MemorySaver(), min_postings=2, max_retries=2)
    result = graph.invoke(
        {"hiring_request": HiringRequest(role="Data Analyst", location="Bangalore")},
        config={"configurable": {"thread_id": "m3-clear"}},
    )

    assert "__interrupt__" not in result
    assert result["final_brief"] is not None
    brief = result["final_brief"]
    assert brief.role == "Data Analyst"
    assert brief.location == "Bangalore"
    assert brief.hiring_outlook.label in {"Favourable", "Competitive", "Hard to fill"}
    assert len(brief.insights) >= 1
    assert result["market_analytics"] is not None
    assert result["market_analytics"].total_postings == 2


# ---------------------------------------------------------------------------
# Unsupported market / zero postings still produces a useful report
# ---------------------------------------------------------------------------

def test_graph_unsupported_market_zero_postings_produces_report(monkeypatch) -> None:
    class _EmptyCoverageProvider(JobProvider):
        name = "youth4work"
        supported_countries = frozenset({"in"})

        def search(self, query: ProviderSearchQuery) -> ProviderSearchResult:
            from app.providers.base import ProviderSearchMetadata
            return ProviderSearchResult(
                postings=[],
                metadata=ProviderSearchMetadata(
                    provider=self.name, page=query.page, has_more=False,
                    records_retrieved=0, pages_fetched=1,
                    coverage_limited=True,
                    errors=["youth4work covers IN only, not us"],
                ),
            )

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(_EmptyCoverageProvider())
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    written = {}
    monkeypatch.setattr(
        "app.graph.nodes.write_run_artifacts",
        lambda **kwargs: written.setdefault("paths", kwargs),
    )

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="No postings due to coverage limitation.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc-texas",
                    "name": "search_jobs",
                    "args": {"query": "Software Engineer", "location": "Austin", "country": "us", "provider": "youth4work"},
                    "type": "tool_call",
                }
            ],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=False,
            ambiguities=["Broad role and state"],
            clarifying_questions=["Discipline?", "City in Texas?"],
            reasoning="Ambiguous.",
        ),
        tool_agent_fn=tool_agent,
    )

    graph = build_graph(llm=fake_llm, checkpointer=MemorySaver(), min_postings=5, max_retries=2)
    config = {"configurable": {"thread_id": "m3-unsupported"}}

    paused = graph.invoke(
        {"hiring_request": HiringRequest(role="Engineer", location="Texas")},
        config=config,
    )
    assert "__interrupt__" in paused

    resumed = graph.invoke(
        Command(resume={"discipline": "Software Engineer", "city": "Austin"}),
        config=config,
    )
    assert "__interrupt__" not in resumed
    assert resumed["final_brief"] is not None
    brief = resumed["final_brief"]
    assert brief.role == "Software Engineer"
    assert brief.location == "Austin"
    assert brief.hiring_outlook.label == "Hard to fill"
    assert "provisional" in brief.hiring_outlook.reason.lower() or "cannot be reliably determined" in brief.hiring_outlook.reason.lower()
    assert "No job postings" in brief.summary or "no job postings" in brief.summary.lower()
