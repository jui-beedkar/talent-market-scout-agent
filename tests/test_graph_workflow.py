"""Mocked integration tests for the LangGraph Talent Market Scout workflow."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.graph.workflow import build_graph
from app.providers.base import JobProvider, ProviderError, ProviderSearchQuery, ProviderSearchResult
from app.providers.registry import ProviderRegistry
from app.providers.youth4work import Youth4workProvider
from app.schemas import ClarityAssessment, HiringRequest


class _FakeStructuredRunnable:
    """Minimal runnable returned by FakeWorkflowChatModel.with_structured_output()."""

    def __init__(self, handler: Callable[[list[BaseMessage]], Any]) -> None:
        self._handler = handler

    def invoke(self, messages: list[BaseMessage], **_kwargs: Any) -> Any:
        return self._handler(messages)


class _FakeBoundToolModel:
    """Minimal runnable returned by FakeWorkflowChatModel.bind_tools()."""

    def __init__(self, handler: Callable[[list[BaseMessage]], AIMessage]) -> None:
        self._handler = handler

    def invoke(self, messages: list[BaseMessage], **_kwargs: Any) -> AIMessage:
        return self._handler(messages)


class FakeWorkflowChatModel(BaseChatModel):
    """Deterministic chat model test double supporting structured output and bind_tools."""

    clarity_fn: Callable[[list[BaseMessage]], ClarityAssessment]
    tool_agent_fn: Callable[[list[BaseMessage]], AIMessage]
    unbound_fn: Callable[[list[BaseMessage]], AIMessage] | None = None

    @property
    def _llm_type(self) -> str:
        return "fake-workflow-chat-model"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        msg = (
            self.unbound_fn(messages)
            if self.unbound_fn is not None
            else AIMessage(content="Completed search.")
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        return _FakeStructuredRunnable(self.clarity_fn)

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return _FakeBoundToolModel(self.tool_agent_fn)


def _mock_youth4work_registry(jobs_by_call: list[list[dict[str, Any]]]) -> ProviderRegistry:
    call_index = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal call_index
        idx = min(call_index, len(jobs_by_call) - 1)
        call_index += 1
        return httpx.Response(
            200,
            json={
                "jobs": jobs_by_call[idx],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    provider = Youth4workProvider(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(provider)
    return registry


def test_clear_request_skips_interrupt_and_executes_tool_node(monkeypatch: Any) -> None:
    registry = _mock_youth4work_registry(
        [
            [
                {
                    "id": "y4w-1",
                    "title": "Data Analyst",
                    "company": "Acme Analytics",
                    "city": "Bangalore",
                    "type": "Full Time",
                    "experienceYears": "1-3",
                    "skills": ["SQL", "Python"],
                    "government": False,
                    "posted": "2026-12-10",
                    "url": "https://www.youth4work.com/jobs/y4w-1",
                },
                {
                    "id": "y4w-2",
                    "title": "Senior Data Analyst",
                    "company": "Beta Insights",
                    "city": "Bangalore",
                    "type": "Full Time",
                    "experienceYears": "3-5",
                    "skills": ["SQL", "Tableau"],
                    "government": False,
                    "posted": "2026-12-11",
                    "url": "https://www.youth4work.com/jobs/y4w-2",
                },
            ]
        ]
    )
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    def tool_agent(messages: list[BaseMessage]) -> AIMessage:
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Retrieved 2 postings for Data Analyst in Bangalore.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc-1",
                    "name": "search_jobs",
                    "args": {
                        "query": "Data Analyst",
                        "location": "Bangalore",
                        "country": "in",
                        "provider": "youth4work",
                    },
                    "type": "tool_call",
                }
            ],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=True,
            ambiguities=[],
            clarifying_questions=[],
            reasoning="Both role and city are specific.",
        ),
        tool_agent_fn=tool_agent,
    )

    graph = build_graph(
        llm=fake_llm,
        checkpointer=MemorySaver(),
        min_postings=2,
        max_retries=2,
    )
    config = {"configurable": {"thread_id": "test-clear-1"}}
    result = graph.invoke(
        {"hiring_request": HiringRequest(role="Data Analyst", location="Bangalore")},
        config=config,
    )

    assert "__interrupt__" not in result
    assert result["clarity_assessment"].is_clear is True
    assert result["clarification_answers"] is None
    assert result["search_attempts"] == 1
    assert len(result["postings"]) == 2
    assert any(isinstance(m, ToolMessage) for m in result["messages"])
    assert result["source_metadata"][0]["provider"] == "youth4work"
    assert result["source_metadata"][0]["records_retrieved"] == 2
    # Milestone 3: the graph now generates a final brief from the retrieved postings.
    assert result["final_brief"] is not None
    assert result["final_brief"].role == "Data Analyst"
    assert result["final_brief"].location == "Bangalore"
    assert result["final_brief"].hiring_outlook.label in {
        "Favourable", "Competitive", "Hard to fill",
    }


def test_ambiguous_request_pauses_and_resumes_on_same_thread(monkeypatch: Any) -> None:
    captured_tool_args: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured_tool_args.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "y4w-90",
                        "title": "Software Engineer",
                        "company": "Austin Cloud Inc",
                        "city": "Austin",
                        "type": "Full Time",
                        "experienceYears": "2-4",
                        "skills": ["Python", "AWS"],
                        "government": False,
                        "posted": "2026-12-12",
                        "url": "https://www.youth4work.com/jobs/y4w-90",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    provider = Youth4workProvider(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    # This workflow test exercises Austin clarification + ToolNode end-to-end;
    # treat the mock provider as US-capable so Youth4work's India-only coverage
    # gate is tested separately.
    provider.supported_countries = frozenset({"us"})
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(provider)
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    def tool_agent(messages: list[BaseMessage]) -> AIMessage:
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Fetched postings after clarification.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc-clarified",
                    "name": "search_jobs",
                    "args": {
                        "query": "Software Engineer",
                        "location": "Austin",
                        "country": "us",
                        "provider": "youth4work",
                    },
                    "type": "tool_call",
                }
            ],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=False,
            ambiguities=["Role 'Engineer' is too broad", "Location 'Texas' covers multiple cities"],
            clarifying_questions=[
                "Which engineering discipline are you hiring for (e.g., software, civil, mechanical)?",
                "Which city in Texas should we target, or the whole state?",
            ],
            reasoning="Both discipline and target city are ambiguous.",
        ),
        tool_agent_fn=tool_agent,
    )

    checkpointer = MemorySaver()
    graph = build_graph(
        llm=fake_llm,
        checkpointer=checkpointer,
        min_postings=1,
        max_retries=2,
    )
    config = {"configurable": {"thread_id": "test-ambiguous-1"}}

    paused = graph.invoke(
        {"hiring_request": HiringRequest(role="Engineer", location="Texas")},
        config=config,
    )

    assert "__interrupt__" in paused
    interrupt_payload = paused["__interrupt__"][0].value
    assert len(interrupt_payload["questions"]) == 2
    assert captured_tool_args == []  # Tool must NOT run before clarification resume.

    answers = {
        "discipline": "Software Engineer",
        "city": "Austin",
    }
    resumed = graph.invoke(Command(resume=answers), config=config)

    assert "__interrupt__" not in resumed
    assert resumed["clarification_answers"] == answers
    assert resumed["search_plan"].primary_role == "Software Engineer"
    assert resumed["search_plan"].location_query == "Austin"
    assert len(captured_tool_args) == 1
    assert captured_tool_args[0] == {"query": "Software Engineer", "city": "Austin", "page": 1}
    assert len(resumed["postings"]) == 1
    assert resumed["postings"][0].title == "Software Engineer"


def test_search_errors_are_handled_and_retry_limit_is_respected(monkeypatch: Any) -> None:
    search_call_count = 0

    class _FailingProvider(JobProvider):
        name = "youth4work"

        def search(self, query: ProviderSearchQuery) -> ProviderSearchResult:
            nonlocal search_call_count
            search_call_count += 1
            raise ProviderError(self.name, "Simulated upstream 503", status_code=503)

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(_FailingProvider())
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    call_idx = 0

    def tool_agent(messages: list[BaseMessage]) -> AIMessage:
        nonlocal call_idx
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Tool call returned an error.")
        call_idx += 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": f"tc-err-{call_idx}",
                    "name": "search_jobs",
                    "args": {"query": "Senior Data Analyst", "location": "Austin"},
                    "type": "tool_call",
                }
            ],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=True,
            ambiguities=[],
            clarifying_questions=[],
            reasoning="Clear request.",
        ),
        tool_agent_fn=tool_agent,
    )

    graph = build_graph(
        llm=fake_llm,
        checkpointer=MemorySaver(),
        min_postings=5,
        max_retries=2,
    )
    result = graph.invoke(
        {"hiring_request": HiringRequest(role="Senior Data Analyst", location="Austin")},
        config={"configurable": {"thread_id": "test-errors-retries"}},
    )

    # 1 initial search + maximum 2 broadened retries = 3 total attempts.
    assert result["search_attempts"] == 3
    assert search_call_count == 3
    assert result["postings"] == []
    assert len(result["search_plan"].broadening_notes) == 2
    assert len(result["errors"]) >= 3
    assert any("Simulated upstream 503" in err for err in result["errors"])


def test_tool_iteration_guard_prevents_infinite_tool_loop(monkeypatch: Any) -> None:
    registry = _mock_youth4work_registry(
        [
            [
                {
                    "id": "y4w-loop-1",
                    "title": "Data Analyst",
                    "company": "Loop Corp",
                    "city": "Bangalore",
                }
            ]
        ]
    )
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    loop_counter = 0

    def always_calls_tool(_messages: list[BaseMessage]) -> AIMessage:
        nonlocal loop_counter
        loop_counter += 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": f"tc-loop-{loop_counter}",
                    "name": "search_jobs",
                    "args": {"query": "Data Analyst", "location": "Bangalore"},
                    "type": "tool_call",
                }
            ],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=True,
            ambiguities=[],
            clarifying_questions=[],
            reasoning="Clear request.",
        ),
        tool_agent_fn=always_calls_tool,
        unbound_fn=always_calls_tool,
    )

    graph = build_graph(
        llm=fake_llm,
        checkpointer=MemorySaver(),
        min_postings=1,
        max_retries=0,
        max_tool_iterations=2,
    )
    result = graph.invoke(
        {"hiring_request": HiringRequest(role="Data Analyst", location="Bangalore")},
        config={"configurable": {"thread_id": "test-tool-guard"}},
    )

    assert loop_counter == 3  # 2 tool-allowed iterations + 1 guarded final turn
    assert result["search_attempts"] == 1
    assert len(result["postings"]) == 1
    assert any("iteration limit" in err.lower() for err in result["errors"])


def test_clarification_target_city_and_original_location_fallback() -> None:
    from app.graph.nodes import _apply_clarifications_to_request

    req = HiringRequest(role="Engineer", location="Texas")
    role, loc = _apply_clarifications_to_request(
        req,
        {"discipline": "Data Engineer", "target_city": "Dallas"},
    )
    assert role == "Data Engineer"
    assert loc == "Dallas"

    role_only, preserved_loc = _apply_clarifications_to_request(
        req,
        {"discipline": "Mechanical Engineer", "target_city": "   "},
    )
    assert role_only == "Mechanical Engineer"
    assert preserved_loc == "Texas"


def test_clarification_generic_answer_keys_map_to_questions() -> None:
    """UI clients submit generic keys (answer_1/answer_2); they must still refine role/location."""
    from app.graph.nodes import _apply_clarifications_to_request

    req = HiringRequest(role="Engineer", location="Texas")
    questions = [
        "Which role or discipline should the search target?",
        "Which city or region should the search cover?",
    ]

    role, loc = _apply_clarifications_to_request(
        req,
        {"answer_1": "Software Engineer", "answer_2": "Austin"},
        questions,
    )
    assert role == "Software Engineer"
    assert loc == "Austin"

    # Answers submitted out of order must still map by the number in the key.
    role_reordered, loc_reordered = _apply_clarifications_to_request(
        req,
        {"answer_2": "Austin", "answer_1": "Software Engineer"},
        questions,
    )
    assert role_reordered == "Software Engineer"
    assert loc_reordered == "Austin"


def test_process_results_handles_structured_content_list_and_dedupes_tool_calls() -> None:
    import json

    from langchain_core.messages import HumanMessage

    from app.graph.nodes import GraphNodes

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=True,
            ambiguities=[],
            clarifying_questions=[],
            reasoning="Clear.",
        ),
        tool_agent_fn=lambda _msgs: AIMessage(content="ok"),
    )
    nodes = GraphNodes(llm=fake_llm, tools=[], min_postings=1, max_retries=0)

    tool_json = json.dumps(
        {
            "ok": True,
            "sources": [{"provider": "youth4work", "page": 1, "has_more": False, "errors": []}],
            "postings": [
                {
                    "posting_id": "youth4work:500",
                    "source": "youth4work",
                    "provider_job_id": "500",
                    "title": "Data Analyst",
                    "company": "Structured Co",
                    "location": "Bangalore",
                }
            ],
        }
    )
    tool_msg = ToolMessage(
        content=[{"type": "text", "text": tool_json}],
        tool_call_id="tc-structured-1",
        name="search_jobs",
    )

    state_after_first = nodes.process_results(
        {
            "hiring_request": HiringRequest(role="Data Analyst", location="Bangalore"),
            "messages": [HumanMessage(content="search"), tool_msg],
            "postings": [],
            "source_metadata": [],
            "errors": [],
            "processed_tool_call_ids": [],
            "search_attempts": 0,
        }
    )
    assert len(state_after_first["postings"]) == 1
    assert state_after_first["processed_tool_call_ids"] == ["tc-structured-1"]

    # Re-running process_results with the same ToolMessage must not duplicate sources/errors.
    state_after_second = nodes.process_results(
        {
            "hiring_request": HiringRequest(role="Data Analyst", location="Bangalore"),
            "messages": [HumanMessage(content="search"), tool_msg],
            "postings": state_after_first["postings"],
            "source_metadata": state_after_first["source_metadata"],
            "errors": state_after_first["errors"],
            "processed_tool_call_ids": state_after_first["processed_tool_call_ids"],
            "search_attempts": state_after_first["search_attempts"],
        }
    )
    assert len(state_after_second["postings"]) == 1
    assert len(state_after_second["source_metadata"]) == 1


def test_thought_signature_preserved_across_tool_roundtrip(monkeypatch: Any) -> None:
    from google.ai.generativelanguage_v1beta.types import (
        Candidate,
        Content,
        FunctionCall,
        GenerateContentResponse,
        Part,
    )
    from langchain_core.messages import HumanMessage

    from app.graph.gemini_compat import ThoughtSignatureChatGoogleGenerativeAI
    from app.tools.jobs import search_jobs

    raw_sig = b"gemini-real-opaque-signature-bytes"
    llm = ThoughtSignatureChatGoogleGenerativeAI(
        model="gemini-3.5-flash-lite",
        google_api_key="dummy-test-key",
    )

    fake_response = GenerateContentResponse(
        candidates=[
            Candidate(
                content=Content(
                    role="model",
                    parts=[
                        Part(
                            function_call=FunctionCall(
                                name="search_jobs",
                                args={"query": "Data Analyst", "location": "Bangalore"},
                            ),
                            thought_signature=raw_sig,
                        )
                    ],
                )
            )
        ]
    )
    monkeypatch.setattr(
        "app.graph.gemini_compat._chat_with_retry",
        lambda **_kwargs: fake_response,
    )

    ai_msg = llm.bind_tools([search_jobs]).invoke(
        [HumanMessage(content="Search Data Analyst in Bangalore")]
    )
    assert isinstance(ai_msg, AIMessage)
    assert len(ai_msg.tool_calls) == 1
    assert "thought_signatures" in ai_msg.additional_kwargs

    tool_msg = ToolMessage(
        content='{"ok": true, "postings": []}',
        tool_call_id=ai_msg.tool_calls[0]["id"],
        name="search_jobs",
    )
    outgoing_request = llm._prepare_request(
        [HumanMessage(content="Search Data Analyst in Bangalore"), ai_msg, tool_msg],
        tools=[search_jobs],
    )
    model_parts = [
        part
        for content in outgoing_request.contents
        if content.role == "model"
        for part in content.parts
        if part.function_call
    ]
    assert len(model_parts) == 1
    assert model_parts[0].thought_signature == raw_sig


def test_clarified_austin_location_remains_authoritative_across_retries(monkeypatch: Any) -> None:
    class _EmptyUSProvider(JobProvider):
        name = "us_stub"
        supported_countries = frozenset({"us"})

        def search(self, query: ProviderSearchQuery) -> ProviderSearchResult:
            from app.providers.base import ProviderSearchMetadata

            return ProviderSearchResult(
                postings=[],
                metadata=ProviderSearchMetadata(
                    provider=self.name,
                    page=query.page,
                    has_more=False,
                    records_retrieved=0,
                    pages_fetched=1,
                ),
            )

    registry = ProviderRegistry(default_provider="us_stub")
    registry.register(_EmptyUSProvider())
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    call_idx = 0

    def tool_agent(messages: list[BaseMessage]) -> AIMessage:
        nonlocal call_idx
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="No postings found in Austin.")
        call_idx += 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": f"tc-austin-{call_idx}",
                    "name": "search_jobs",
                    "args": {
                        "query": "Software Engineer",
                        "location": "Austin",
                        "country": "us",
                        "provider": "us_stub",
                    },
                    "type": "tool_call",
                }
            ],
        )

    fake_llm = FakeWorkflowChatModel(
        clarity_fn=lambda _msgs: ClarityAssessment(
            is_clear=False,
            ambiguities=["Role and location are broad"],
            clarifying_questions=["Which discipline?", "Which city in Texas?"],
            reasoning="Ambiguous.",
        ),
        tool_agent_fn=tool_agent,
    )

    graph = build_graph(
        llm=fake_llm,
        checkpointer=MemorySaver(),
        min_postings=5,
        max_retries=2,
    )
    config = {"configurable": {"thread_id": "test-austin-authoritative"}}
    paused = graph.invoke(
        {"hiring_request": HiringRequest(role="Engineer", location="Texas")},
        config=config,
    )
    assert "__interrupt__" in paused

    resumed = graph.invoke(
        Command(resume={"discipline": "Software Engineer", "city": "Austin"}),
        config=config,
    )
    assert resumed["search_attempts"] == 3
    assert resumed["search_plan"].location_query == "Austin"
    assert resumed["search_plan"].country_code == "us"
    assert all("Austin" in note for note in resumed["search_plan"].broadening_notes)


def test_texas_request_rejects_indian_youth4work_results_and_records_limitation(
    monkeypatch: Any,
) -> None:
    http_calls = 0

    def indian_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        http_calls += 1
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "y4w-in-1",
                        "title": "Software Engineer",
                        "company": "India Tech Pvt Ltd",
                        "city": "Bangalore",
                    },
                    {
                        "id": "y4w-in-2",
                        "title": "Software Engineer",
                        "company": "Mumbai Systems",
                        "city": "Mumbai",
                    },
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    y4w = Youth4workProvider(
        client=httpx.Client(transport=httpx.MockTransport(indian_handler)),
        max_retries=0,
    )
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(y4w)
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    def tool_agent(messages: list[BaseMessage]) -> AIMessage:
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Youth4work does not cover US/Austin.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc-texas-1",
                    "name": "search_jobs",
                    "args": {
                        "query": "Software Engineer",
                        "location": "Austin",
                        "country": "us",
                        "provider": "youth4work",
                    },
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

    graph = build_graph(
        llm=fake_llm,
        checkpointer=MemorySaver(),
        min_postings=2,
        max_retries=2,
    )
    config = {"configurable": {"thread_id": "test-texas-coverage"}}
    graph.invoke(
        {"hiring_request": HiringRequest(role="Engineer", location="Texas")},
        config=config,
    )
    resumed = graph.invoke(
        Command(resume={"discipline": "Software Engineer", "city": "Austin"}),
        config=config,
    )

    # Pre-fetch coverage gate blocks India-only provider without accepting Indian results.
    assert http_calls == 0
    assert resumed["postings"] == []
    assert resumed["search_plan"].primary_role == "Software Engineer"
    assert resumed["search_plan"].location_query == "Austin"
    assert resumed["search_plan"].country_code == "us"
    assert any("coverage limitation" in err.lower() for err in resumed["errors"])
    assert any("coverage limitation" in note.lower() for note in resumed["run_notes"])

    # Also verify post-fetch geographic filter rejects Indian postings even if a provider
    # without country metadata returns them for a US/Texas query.
    global_mock = Youth4workProvider(
        client=httpx.Client(transport=httpx.MockTransport(indian_handler)),
        max_retries=0,
    )
    global_mock.supported_countries = None
    unrestricted_registry = ProviderRegistry(default_provider="youth4work")
    unrestricted_registry.register(global_mock)
    filtered = unrestricted_registry.search(
        ProviderSearchQuery(query="Software Engineer", location="Austin", country="us"),
        providers="youth4work",
    )
    assert http_calls == 1
    assert filtered.postings == []
    assert any("geographically irrelevant" in err.lower() for err in filtered.sources[0].errors)
