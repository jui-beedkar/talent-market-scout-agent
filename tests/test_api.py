"""Tests for the FastAPI backend layer wrapping the LangGraph agent.

These tests reuse the existing compiled graph and backend modules through the
HTTP API, verifying request validation, start/pause/resume, report and
postings retrieval, dashboard metrics, and zero-posting handling — without
duplicating business logic.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.providers.base import JobProvider, ProviderSearchMetadata, ProviderSearchResult
from app.providers.registry import ProviderRegistry
from app.providers.youth4work import Youth4workProvider
from app.schemas import ClarityAssessment

from app.graph.workflow import build_graph

# Import the FastAPI app from the API layer.
from app.api import app as fastapi_app  # noqa: E402


client = TestClient(fastapi_app)


class _FakeStructuredRunnable:
    def __init__(self, handler):
        self._handler = handler

    def invoke(self, messages, **_kwargs):
        return self._handler(messages)


class _FakeBoundToolModel:
    def __init__(self, handler):
        self._handler = handler

    def invoke(self, messages, **_kwargs):
        return self._handler(messages)


class FakeWorkflowChatModel:
    """Deterministic chat model double supporting structured output and bind_tools."""

    clarity_fn: Any
    tool_agent_fn: Any
    unbound_fn: Any = None

    def __init__(self, clarity_fn, tool_agent_fn, unbound_fn=None):
        self.clarity_fn = clarity_fn
        self.tool_agent_fn = tool_agent_fn
        self.unbound_fn = unbound_fn

    def _llm_type(self) -> str:
        return "fake-workflow-chat-model"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        msg = self.unbound_fn(messages) if self.unbound_fn is not None else AIMessage(content="Completed search.")
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def with_structured_output(self, schema, **kwargs):
        return _FakeStructuredRunnable(self.clarity_fn)

    def bind_tools(self, tools, **kwargs):
        return _FakeBoundToolModel(self.tool_agent_fn)


def _mock_registry(jobs_by_call, supported="in"):
    call_index = 0

    def handler(_request):
        nonlocal call_index
        idx = min(call_index, len(jobs_by_call) - 1)
        call_index += 1
        return httpx.Response(200, json={"jobs": jobs_by_call[idx], "page": 1, "pageSize": 20, "hasMore": False})

    provider = Youth4workProvider(client=httpx.Client(transport=httpx.MockTransport(handler)), max_retries=0)
    provider.supported_countries = frozenset({supported})
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(provider)
    return registry


def _empty_registry():
    class _EmptyProvider(JobProvider):
        name = "youth4work"
        supported_countries = frozenset({"in"})

        def search(self, query):
            return ProviderSearchResult(
                postings=[],
                metadata=ProviderSearchMetadata(
                    provider=self.name, page=query.page, has_more=False, records_retrieved=0
                ),
            )

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(_EmptyProvider())
    return registry


def _make_graph(clarity_fn, tool_agent_fn, unbound_fn=None, registry=None):
    fake_llm = FakeWorkflowChatModel(clarity_fn, tool_agent_fn, unbound_fn)
    import app.tools.jobs as jobs_mod

    if registry is not None:
        patcher = patch.object(jobs_mod, "get_default_registry", lambda: registry)
        patcher.start()
    return build_graph(llm=fake_llm, checkpointer=None, min_postings=2, max_retries=2)


def _wait_for_completion(run_id: str, timeout: float = 30.0) -> dict[str, Any]:
    """Poll the analysis status endpoint until the run leaves 'running'."""
    import time

    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        resp = client.get(f"/api/analyses/{run_id}")
        assert resp.status_code == 200, resp.text
        last = resp.json()
        if last.get("status") != "running":
            return last
        time.sleep(0.5)
    raise AssertionError(f"Run {run_id} did not complete; last status: {last}")


# ---------------------------------------------------------------------------
# Request validation
# ---------------------------------------------------------------------------


def test_api_start_analysis_validation_missing_role():
    """POST /api/analyses with missing required fields returns 422."""
    resp = client.post("/api/analyses", json={"location": "Bangalore"})
    assert resp.status_code == 422, resp.text


def test_api_start_analysis_validation_empty_role():
    resp = client.post("/api/analyses", json={"role": "", "location": "Bangalore"})
    assert resp.status_code == 422, resp.text


def test_api_start_analysis_validation_bad_currency():
    resp = client.post(
        "/api/analyses",
        json={"role": "Data Analyst", "location": "Bangalore", "currency": "USDX"},
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# Clear request (skips clarification)
# ---------------------------------------------------------------------------


def test_api_clear_request_skips_interrupt(monkeypatch):
    """A clear request runs to completion without pausing."""

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Retrieved 2 postings.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Data Analyst", "location": "Bangalore", "country": "in", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    registry = _mock_registry([
        [
            {"id": "y4w-1", "title": "Data Analyst", "company": "Acme Analytics", "city": "Bangalore",
             "type": "Full Time", "experienceYears": "1-3", "skills": ["SQL", "Python"], "government": False,
             "posted": "2026-12-10", "url": "https://www.youth4work.com/jobs/y4w-1"},
            {"id": "y4w-2", "title": "Senior Data Analyst", "company": "Beta Insights", "city": "Bangalore",
             "type": "Full Time", "experienceYears": "3-5", "skills": ["SQL", "Tableau"], "government": False,
             "posted": "2026-12-11", "url": "https://www.youth4work.com/jobs/y4w-2"},
        ]
    ])

    graph = _make_graph(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=tool_agent,
        registry=registry,
    )
    monkeypatch.setattr("app.api.get_graph", lambda: graph)

    resp = client.post("/api/analyses", json={"role": "Data Analyst", "location": "Bangalore"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "running"
    run_id = data["run_id"]

    final = _wait_for_completion(run_id)
    assert final["status"] == "complete", final
    assert final["internal_run_id"] is not None
    assert final["postings_count"] == 2
    assert "Generating market brief" in final["stages"]


# ---------------------------------------------------------------------------
# Ambiguous request (pauses for clarification)
# ---------------------------------------------------------------------------


def test_api_ambiguous_request_pauses(monkeypatch):
    """An ambiguous request returns 'clarifying' with the agent's actual questions."""

    def tool_agent(messages):
        return AIMessage(content="", tool_calls=[])

    graph = _make_graph(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=False,
            ambiguities=["Role too broad", "Location is a state"],
            clarifying_questions=[
                "Which engineering discipline are you hiring for?",
                "Which city in Texas should we target?",
            ],
            reasoning="Ambiguous.",
        ),
        tool_agent_fn=tool_agent,
    )
    monkeypatch.setattr("app.api.get_graph", lambda: graph)

    resp = client.post("/api/analyses", json={"role": "Engineer", "location": "Texas"})
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["run_id"]

    final = _wait_for_completion(run_id)
    assert final["status"] == "clarifying", final
    payload = final["interrupt_payload"]
    assert len(payload["questions"]) == 2
    assert "Which engineering discipline" in payload["questions"][0]
    # Tool must NOT run before clarification resume.
    assert final.get("postings_count", 0) == 0


# ---------------------------------------------------------------------------
# Resume on the same thread
# ---------------------------------------------------------------------------


def test_api_resume_same_thread(monkeypatch):
    """Resuming with answers continues the same thread, not a new graph."""

    captured = {"thread_id": None}

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Fetched after clarification.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Software Engineer", "location": "Austin", "country": "us", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    registry = _mock_registry([
        [
            {"id": "y4w-3", "title": "Software Engineer", "company": "TechCo", "city": "Austin",
             "type": "Full Time", "experienceYears": "3-5", "skills": ["Python", "AWS"], "government": False,
             "posted": "2026-12-10", "url": "https://www.youth4work.com/jobs/y4w-3"},
        ]
    ])

    graph = _make_graph(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=False,
            ambiguities=["Broad"],
            clarifying_questions=["Discipline?", "City?"],
            reasoning="Ambiguous.",
        ),
        tool_agent_fn=tool_agent,
        registry=registry,
    )
    monkeypatch.setattr("app.api.get_graph", lambda: graph)

    start = client.post("/api/analyses", json={"role": "Engineer", "location": "Texas"})
    assert start.status_code == 200, start.text
    run_id = start.json()["run_id"]
    captured["thread_id"] = run_id

    final = _wait_for_completion(run_id)
    assert final["status"] == "clarifying", final

    resumed = client.post(f"/api/analyses/{run_id}/resume", json={
        "answers": {"discipline": "Software Engineer", "city": "Austin"}
    })
    assert resumed.status_code == 200, resumed.text
    rd = resumed.json()
    assert rd["status"] == "complete", rd
    assert rd["run_id"] == run_id  # same thread id

    # Final state via GET should reflect completion.
    got = client.get(f"/api/analyses/{run_id}")
    assert got.json()["status"] == "complete"


# ---------------------------------------------------------------------------
# Report retrieval
# ---------------------------------------------------------------------------


def test_api_get_report(monkeypatch):
    """GET /api/analyses/{run_id}/report returns the saved MarketBrief."""

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Retrieved 2 postings.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Data Analyst", "location": "Bangalore", "country": "in", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    registry = _mock_registry([
        [
            {"id": "y4w-1", "title": "Data Analyst", "company": "Acme Analytics", "city": "Bangalore",
             "type": "Full Time", "experienceYears": "1-3", "skills": ["SQL", "Python"], "government": False,
             "posted": "2026-12-10", "url": "https://www.youth4work.com/jobs/y4w-1"},
        ]
    ])

    graph = _make_graph(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=tool_agent,
        registry=registry,
    )
    monkeypatch.setattr("app.api.get_graph", lambda: graph)

    start = client.post("/api/analyses", json={"role": "Data Analyst", "location": "Bangalore"})
    run_id = start.json()["run_id"]
    _wait_for_completion(run_id)

    resp = client.get(f"/api/analyses/{run_id}/report")
    assert resp.status_code == 200, resp.text
    brief = resp.json()
    assert brief["role"] == "Data Analyst"
    assert brief["location"] == "Bangalore"
    assert "summary" in brief
    assert "hiring_outlook" in brief


def test_api_get_report_not_found():
    resp = client.get("/api/analyses/does-not-exist-run-id/report")
    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# Postings retrieval
# ---------------------------------------------------------------------------


def test_api_get_postings(monkeypatch):
    """GET /api/analyses/{run_id}/postings returns normalized postings."""

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Retrieved postings.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Data Analyst", "location": "Bangalore", "country": "in", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    registry = _mock_registry([
        [
            {"id": "y4w-1", "title": "Data Analyst", "company": "Acme Analytics", "city": "Bangalore",
             "type": "Full Time", "experienceYears": "1-3", "skills": ["SQL", "Python"], "government": False,
             "posted": "2026-12-10", "url": "https://www.youth4work.com/jobs/y4w-1"},
        ]
    ])

    graph = _make_graph(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=tool_agent,
        registry=registry,
    )
    monkeypatch.setattr("app.api.get_graph", lambda: graph)

    start = client.post("/api/analyses", json={"role": "Data Analyst", "location": "Bangalore"})
    run_id = start.json()["run_id"]
    _wait_for_completion(run_id)

    resp = client.get(f"/api/analyses/{run_id}/postings")
    assert resp.status_code == 200, resp.text
    postings = resp.json()
    assert isinstance(postings, list)
    assert len(postings) == 1
    assert postings[0]["title"] == "Data Analyst"


# ---------------------------------------------------------------------------
# Dashboard metrics
# ---------------------------------------------------------------------------


def test_api_dashboard_metrics(monkeypatch):
    """Dashboard metrics are computed from actual completed run artifacts."""

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Retrieved postings.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Data Analyst", "location": "Bangalore", "country": "in", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    registry = _mock_registry([
        [
            {"id": "y4w-m1", "title": "Data Analyst", "company": "Acme", "city": "Bangalore",
             "type": "Full Time", "experienceYears": "1-3", "skills": ["SQL"], "government": False,
             "posted": "2026-12-10", "url": "https://www.youth4work.com/jobs/y4w-m1"},
        ]
    ])

    graph = _make_graph(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=tool_agent,
        registry=registry,
    )
    monkeypatch.setattr("app.api.get_graph", lambda: graph)

    client.post("/api/analyses", json={"role": "Data Analyst", "location": "Bangalore"})

    resp = client.get("/api/dashboard/metrics")
    assert resp.status_code == 200, resp.text
    m = resp.json()
    assert m["total_runs"] >= 1
    assert m["completed_analyses"] >= 1
    assert m["total_postings"] >= 1
    assert m["markets_analyzed"] >= 1
    assert m["latest_analysis_date"] is not None


# ---------------------------------------------------------------------------
# Zero-posting report
# ---------------------------------------------------------------------------


def test_api_zero_posting_report(monkeypatch):
    """A zero-posting run still completes and produces a report (no fabrication)."""

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="No postings found.")
        return AIMessage(content="No postings found.", tool_calls=[])

    graph = _make_graph(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=tool_agent,
        unbound_fn=lambda _msgs: AIMessage(content="No postings found.", tool_calls=[]),
        registry=_empty_registry(),
    )
    monkeypatch.setattr("app.api.get_graph", lambda: graph)

    start = client.post("/api/analyses", json={"role": "Data Analyst", "location": "Bangalore"})
    run_id = start.json()["run_id"]
    final = _wait_for_completion(run_id)
    assert final["status"] == "complete", final

    resp = client.get(f"/api/analyses/{run_id}/report")
    assert resp.status_code == 200, resp.text
    brief = resp.json()
    assert brief["role"] == "Data Analyst"
    assert brief["hiring_outlook"]["label"] == "Hard to fill"

    postings = client.get(f"/api/analyses/{run_id}/postings").json()
    assert postings == []

    # Zero-posting runs should not inflate completed-analysis metrics.
    m = client.get("/api/dashboard/metrics").json()
    assert m["zero_posting_runs"] >= 1


# ---------------------------------------------------------------------------
# API failures
# ---------------------------------------------------------------------------


def test_api_resume_unknown_run():
    resp = client.post("/api/analyses/does-not-exist/resume", json={"answers": {}})
    assert resp.status_code == 404, resp.text


def test_api_get_analysis_unknown_run():
    resp = client.get("/api/analyses/does-not-exist")
    assert resp.status_code == 404, resp.text


def test_api_list_analyses():
    resp = client.get("/api/analyses")
    assert resp.status_code == 200, resp.text
    assert isinstance(resp.json(), list)
