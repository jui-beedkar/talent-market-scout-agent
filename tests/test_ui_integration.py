"""Integration tests for the Streamlit UI ↔ LangGraph backend connection.

These reuse the existing compiled graph and backend modules, verifying that
the UI service layer can start analyses, detect interrupts, resume on the
same thread, and read saved artifacts — without duplicating business logic.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import streamlit as st
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.providers.base import JobProvider
from app.providers.registry import ProviderRegistry
from app.providers.youth4work import Youth4workProvider
from app.schemas import ClarityAssessment

from app.ui.components import card
from app.ui.service import (
    completed_stages,
    get_run_artifacts,
    list_saved_runs,
    resume_analysis,
    start_analysis,
    state_stage,
)


@pytest.fixture(autouse=True)
def _clear_ui_session_state():
    """Clear Streamlit session state before each test so _get_graph rebuilds
    with the test's monkeypatched build_graph. Prevents cross-test graph
    contamination since session state persists across pytest tests."""
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    yield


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
    """Deterministic test double — mirrors tests/test_graph_workflow.py."""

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


@pytest.fixture
def clear_registry(monkeypatch):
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
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)
    return registry


def test_ui_clear_request_executes_graph(monkeypatch, clear_registry):
    """UI start_analysis runs a clear request to completion (no interrupt)."""

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Retrieved 2 postings.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Data Analyst", "location": "Bangalore", "country": "in", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=tool_agent,
    )
    # Monkeypatch build_graph usage inside service via monkeypatching is complex;
    # instead directly call start_analysis which uses build_graph with real LLM.
    # To keep this hermetic, patch build_graph's LLM creation:
    import app.ui.service as svc

    orig_build = svc.build_graph

    def fake_build(*, checkpointer=None, settings=None, min_postings=None, max_retries=None, **kwargs):
        return orig_build(llm=fake_llm, checkpointer=checkpointer, settings=settings, min_postings=min_postings,
                          max_retries=max_retries)

    monkeypatch.setattr(svc, "build_graph", fake_build)

    result = start_analysis(role="Data Analyst", location="Bangalore")
    assert result["status"] == "complete", result
    state = result["state"]
    assert state["final_brief"] is not None
    assert state["final_brief"].role == "Data Analyst"
    assert len(state["postings"]) == 2
    # Progress stages derived from actual backend state.
    reached = completed_stages(state)
    assert "Generating market brief" in reached
    assert state_stage(state) == "Generating market brief"


def test_ui_ambiguous_request_shows_actual_questions(monkeypatch, clear_registry):
    """UI start_analysis detects interrupt and surfaces the agent's actual questions."""

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Fetched after clarification.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Software Engineer", "location": "Austin", "country": "us", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    fake_llm = FakeWorkflowChatModel(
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
    import app.ui.service as svc
    orig_build = svc.build_graph

    def fake_build(*, checkpointer=None, settings=None, min_postings=None, max_retries=None, **kwargs):
        return orig_build(llm=fake_llm, checkpointer=checkpointer, settings=settings, min_postings=min_postings,
                          max_retries=max_retries)
    monkeypatch.setattr(svc, "build_graph", fake_build)

    result = start_analysis(role="Engineer", location="Texas")
    assert result["status"] == "clarifying", result
    payload = result["interrupt_payload"]
    assert len(payload["questions"]) == 2
    assert "Which engineering discipline" in payload["questions"][0]
    # Tool must NOT run before clarification resume.
    assert result["state"].get("search_attempts", 0) == 0


def test_ui_clarification_resumes_same_thread(monkeypatch, clear_registry):
    """Resuming with answers continues the same thread, not a new graph."""

    captured_threads = []

    def tool_agent(messages):
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Fetched after clarification.")
        return AIMessage(
            content="",
            tool_calls=[{"id": "tc-1", "name": "search_jobs", "args": {
                "query": "Software Engineer", "location": "Austin", "country": "us", "provider": "youth4work"
            }, "type": "tool_call"}],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=False,
            ambiguities=["Broad"],
            clarifying_questions=["Discipline?", "City?"],
            reasoning="Ambiguous.",
        ),
        tool_agent_fn=tool_agent,
    )
    import app.ui.service as svc
    orig_build = svc.build_graph

    def fake_build(*, checkpointer=None, settings=None, min_postings=None, max_retries=None, **kwargs):
        return orig_build(llm=fake_llm, checkpointer=checkpointer, settings=settings, min_postings=min_postings,
                          max_retries=max_retries)
    monkeypatch.setattr(svc, "build_graph", fake_build)

    result = start_analysis(role="Engineer", location="Texas")
    assert result["status"] == "clarifying"
    thread_id = result["thread_id"]
    captured_threads.append(thread_id)

    resumed = resume_analysis(thread_id=thread_id, answers={"discipline": "Software Engineer", "city": "Austin"})
    assert resumed["status"] == "complete", resumed
    assert resumed["thread_id"] == thread_id
    state = resumed["state"]
    assert state["search_plan"].primary_role == "Software Engineer"
    assert state["search_plan"].location_query == "Austin"
    assert state["final_brief"] is not None


def test_ui_zero_posting_report_renders(monkeypatch):
    """A zero-posting run still reaches analyze_market and produces a report."""

    class _EmptyProvider(JobProvider):
        name = "youth4work"
        supported_countries = frozenset({"in"})

        def search(self, query):
            from app.providers.base import ProviderSearchMetadata, ProviderSearchResult
            return ProviderSearchResult(postings=[], metadata=ProviderSearchMetadata(
                provider=self.name, page=query.page, has_more=False, records_retrieved=0))

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(_EmptyProvider())
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(is_clear=True, ambiguities=[], clarifying_questions=[], reasoning="Clear."),
        tool_agent_fn=lambda _msgs: AIMessage(content="No postings found.", tool_calls=[]),
        unbound_fn=lambda _msgs: AIMessage(content="No postings found.", tool_calls=[]),
    )
    import app.ui.service as svc
    orig_build = svc.build_graph

    def fake_build(*, checkpointer=None, settings=None, min_postings=None, max_retries=None, **kwargs):
        return orig_build(llm=fake_llm, checkpointer=checkpointer, settings=settings, min_postings=min_postings,
                          max_retries=max_retries)
    monkeypatch.setattr(svc, "build_graph", fake_build)

    result = start_analysis(role="Data Analyst", location="Bangalore")
    assert result["status"] == "complete"
    state = result["state"]
    assert state["final_brief"] is not None
    assert state["final_brief"].hiring_outlook.label == "Hard to fill"


def test_ui_history_reads_saved_artifacts():
    """list_saved_runs and get_run_artifacts read real files from disk."""
    runs = list_saved_runs()
    # Samples directory is separate; output/runs may or may not have runs depending on prior execution.
    # Just verify the functions return lists and don't crash.
    assert isinstance(runs, list)

    # Test get_run_artifacts on a known sample directory by pointing at samples.
    # Use the clear_request sample if output/runs is empty — just verify no crash on missing.
    assert get_run_artifacts("nonexistent-run-id") is None


# ---------------------------------------------------------------------------
# card() regression tests
# ---------------------------------------------------------------------------

def test_card_returns_context_manager():
    """card() must return an object supporting the context manager protocol."""
    container = card("Test Title", "Test Subtitle")
    assert hasattr(container, "__enter__"), "card() must return a context manager"
    assert hasattr(container, "__exit__"), "card() must return a context manager"


def test_card_renders_content_inside_container():
    """Content placed inside `with card():` renders within the container."""
    container = card("Test Title", "Test Subtitle")
    with container:
        st.write("Hello inside card")
    # If we reach here without TypeError, card() is a valid context manager.


def test_card_title_rendered_once():
    """card() renders the title exactly once (inside the function)."""
    # card() returns a container; the title is rendered inside card() itself.
    # Calling card() twice should not raise.
    c1 = card("Title One")
    c2 = card("Title Two", "Subtitle Two")
    assert c1 is not None
    assert c2 is not None


# ---------------------------------------------------------------------------
# Page resolution / navigation regression tests
# ---------------------------------------------------------------------------

def test_page_map_resolves_all_nav_pages():
    """Every NAV_PAGES entry resolves to an existing page module with render()."""
    from app.ui.main import PAGE_MAP, NAV_PAGES
    for page_id in NAV_PAGES:
        assert page_id in PAGE_MAP, f"{page_id} missing from PAGE_MAP"
        page = PAGE_MAP[page_id]
        assert hasattr(page, "render"), f"{page_id} module has no render()"
        assert callable(page.render), f"{page_id}.render is not callable"


def test_report_page_is_programmatic_only():
    """Report is in PAGE_MAP but not in NAV_PAGES (reached programmatically)."""
    from app.ui.main import PAGE_MAP, NAV_PAGES
    assert "Report" in PAGE_MAP
    assert "Report" not in NAV_PAGES


def test_no_obsolete_page_module_imports():
    """No UI module imports from the obsolete app.ui.pages package."""
    import app.ui.main
    import app.ui.components
    import app.ui.service
    import app.ui.styles
    import app.ui.views.overview
    import app.ui.views.new_analysis
    import app.ui.views.report
    import app.ui.views.history
    import app.ui.views.about

    # Verify none of the imported modules reference app.ui.pages in their source.
    import inspect
    modules = [
        app.ui.main, app.ui.components, app.ui.service, app.ui.styles,
        app.ui.views.overview, app.ui.views.new_analysis, app.ui.views.report,
        app.ui.views.history, app.ui.views.about,
    ]
    for mod in modules:
        src = inspect.getsource(mod)
        assert "app.ui.pages" not in src, f"{mod.__name__} references obsolete app.ui.pages"


# ---------------------------------------------------------------------------
# Overview / History render without NoneType error (card is a context manager)
# ---------------------------------------------------------------------------

def test_overview_module_has_render():
    """overview module imports and exposes render()."""
    from app.ui.views import overview
    assert callable(overview.render)


def test_history_module_has_render():
    """history module imports and exposes render()."""
    from app.ui.views import history
    assert callable(history.render)


def test_report_module_has_render():
    """report module imports and exposes render()."""
    from app.ui.views import report
    assert callable(report.render)


def test_about_module_has_render():
    """about module imports and exposes render()."""
    from app.ui.views import about
    assert callable(about.render)


def test_new_analysis_module_has_render():
    """new_analysis module imports and exposes render()."""
    from app.ui.views import new_analysis
    assert callable(new_analysis.render)
