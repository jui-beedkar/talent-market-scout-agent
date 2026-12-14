"""Mocked tests for provider fan-out and the authoritative country-resolution path.

These tests assert the reliability contract added on top of the existing graph:

* default search always queries every eligible registered provider;
* an LLM-supplied ``provider`` tool argument cannot restrict that fan-out;
* one provider's failure never blocks results from another;
* the market country is resolved through one shared path
  (:func:`app.providers.base.resolve_target_country`) and is never silently
  assumed (e.g. US) when a location such as "Remote" cannot be resolved;
* an explicit user-supplied country always wins over an inferred one;
* human-in-the-loop pause/resume is unchanged.

All providers use ``httpx.MockTransport``; no live API call is made and no
Adzuna quota is consumed.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import ToolNode
from langgraph.types import Command

from app.graph.workflow import build_graph
from app.providers.adzuna import AdzunaProvider
from app.providers.base import ProviderSearchQuery, resolve_target_country
from app.providers.registry import ProviderRegistry
from app.providers.youth4work import Youth4workProvider
from app.schemas import ClarityAssessment, HiringRequest
from app.tools.jobs import execute_search_jobs, search_jobs
from tests.test_graph_workflow import FakeWorkflowChatModel


def _adzuna_provider(handler: Any, *, default_country: str = "us") -> AdzunaProvider:
    return AdzunaProvider(
        app_id="test-app-id",
        app_key="test-app-key",
        default_country=default_country,
        max_retries=0,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _youth4work_provider(handler: Any) -> Youth4workProvider:
    return Youth4workProvider(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )


def _adzuna_payload(
    job_id: str = "a-1",
    *,
    title: str = "Data Analyst",
    company: str = "Acme Analytics",
    location: str = "Bangalore",
) -> dict[str, Any]:
    return {
        "count": 1,
        "results": [
            {
                "id": job_id,
                "title": title,
                "company": {"display_name": company},
                "location": {"display_name": location},
                "redirect_url": f"https://adzuna.example/{job_id}",
            }
        ],
    }


def _youth4work_payload(
    job_id: str = "y-1",
    *,
    title: str = "Data Analyst",
    company: str = "Beta Insights",
    city: str = "Bangalore",
) -> dict[str, Any]:
    return {
        "jobs": [{"id": job_id, "title": title, "company": company, "city": city}],
        "page": 1,
        "pageSize": 20,
        "hasMore": False,
    }


def _two_provider_registry(
    adzuna_handler: Any,
    youth4work_handler: Any,
    *,
    default_country: str = "us",
) -> ProviderRegistry:
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(_adzuna_provider(adzuna_handler, default_country=default_country))
    registry.register(_youth4work_provider(youth4work_handler))
    return registry


def _sources_by_provider(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {src["provider"]: src for src in payload["sources"]}


# --- 1. India -> both providers ------------------------------------------------


def test_india_location_fans_out_to_adzuna_and_youth4work() -> None:
    adzuna_paths: list[str] = []
    youth4work_calls = 0

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        adzuna_paths.append(request.url.path)
        return httpx.Response(200, json=_adzuna_payload("a-in-1", company="Acme Analytics"))

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(200, json=_youth4work_payload("y-in-1", company="Beta Insights"))

    registry = _two_provider_registry(adzuna_handler, youth4work_handler)

    # Country is resolved from the location alone (no explicit country hint).
    payload = execute_search_jobs(query="Data Analyst", location="Bangalore", registry=registry)

    assert payload["ok"] is True
    assert adzuna_paths == ["/v1/api/jobs/in/search/1"]
    assert youth4work_calls == 1
    by_provider = _sources_by_provider(payload)
    assert set(by_provider) == {"adzuna", "youth4work"}
    assert by_provider["adzuna"]["coverage_limited"] is False
    assert by_provider["youth4work"]["coverage_limited"] is False
    assert by_provider["adzuna"]["records_retrieved"] == 1
    assert by_provider["youth4work"]["records_retrieved"] == 1
    assert payload["deduplicated_count"] == 2


# --- 2. UK -> Adzuna only ------------------------------------------------------


def test_uk_location_queries_adzuna_only() -> None:
    adzuna_paths: list[str] = []
    youth4work_calls = 0

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        adzuna_paths.append(request.url.path)
        return httpx.Response(
            200,
            json=_adzuna_payload("a-gb-1", company="London Tech", location="London"),
        )

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(200, json=_youth4work_payload("y-gb-1"))

    registry = _two_provider_registry(adzuna_handler, youth4work_handler)

    payload = execute_search_jobs(query="Data Analyst", location="London", registry=registry)

    assert adzuna_paths == ["/v1/api/jobs/gb/search/1"]
    assert youth4work_calls == 0  # India-only provider must not be queried for the UK.
    by_provider = _sources_by_provider(payload)
    assert by_provider["adzuna"]["coverage_limited"] is False
    assert by_provider["adzuna"]["records_retrieved"] == 1
    assert by_provider["youth4work"]["records_retrieved"] == 0
    assert by_provider["youth4work"]["coverage_limited"] is True
    assert by_provider["youth4work"]["errors"]
    assert payload["ok"] is True
    assert payload["deduplicated_count"] == 1


# --- 3. Unsupported country -> clear coverage limitation -----------------------


def test_unsupported_country_reports_clear_coverage_limitation() -> None:
    http_calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        http_calls += 1
        return httpx.Response(200, json={"count": 0, "results": []})

    registry = _two_provider_registry(handler, handler)

    payload = execute_search_jobs(
        query="Data Analyst", location="Tokyo", country="jp", registry=registry
    )

    assert http_calls == 0  # No provider is searched for an unsupported market.
    assert payload["ok"] is False
    assert payload["deduplicated_count"] == 0
    sources = payload["sources"]
    assert {src["provider"] for src in sources} == {"adzuna", "youth4work"}
    assert all(src["coverage_limited"] for src in sources)
    for src in sources:
        assert src["errors"]
        message = " ".join(src["errors"])
        assert "coverage limitation" in message.lower()
        assert "JP" in message


# --- 4. Remote / unknown location -> no silent US assumption --------------------


def test_resolver_never_assumes_us_for_remote_or_unknown_location() -> None:
    for location in ("Remote", "Atlantis", "Nowhere Special", "", None):
        assert resolve_target_country(None, location) is None
    # Recognized cues still resolve, and an explicit hint always resolves.
    assert resolve_target_country(None, "Bangalore") == "in"
    assert resolve_target_country(None, "London") == "gb"


@pytest.mark.parametrize("location", ["Remote", "Atlantis", "Nowhere Special"])
def test_unresolved_location_does_not_trigger_unrestricted_search(location: str) -> None:
    adzuna_paths: list[str] = []
    youth4work_calls = 0

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        adzuna_paths.append(request.url.path)
        return httpx.Response(200, json=_adzuna_payload())

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(200, json=_youth4work_payload())

    registry = _two_provider_registry(adzuna_handler, youth4work_handler)

    payload = execute_search_jobs(query="Data Analyst", location=location, registry=registry)

    # Neither provider may be searched, and no /us/ (or any) Adzuna request is made.
    assert adzuna_paths == []
    assert youth4work_calls == 0
    assert payload["ok"] is False
    sources = payload["sources"]
    assert {src["provider"] for src in sources} == {"adzuna", "youth4work"}
    assert all(src["coverage_limited"] for src in sources)
    for src in sources:
        assert "coverage limitation" in " ".join(src["errors"]).lower()


# --- 5. Explicit country takes precedence over inferred ------------------------


def test_explicit_country_takes_precedence_over_inferred_location() -> None:
    assert resolve_target_country("in", "London") == "in"
    assert resolve_target_country("us", "Bangalore") == "us"

    adzuna_paths: list[str] = []
    youth4work_calls = 0

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        adzuna_paths.append(request.url.path)
        return httpx.Response(200, json=_adzuna_payload("a-1"))

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(200, json=_youth4work_payload("y-1"))

    registry = _two_provider_registry(adzuna_handler, youth4work_handler)

    # Explicit country="in" must win over the London (gb) location cue.
    payload = execute_search_jobs(
        query="Data Analyst", location="London", country="in", registry=registry
    )

    assert adzuna_paths == ["/v1/api/jobs/in/search/1"]
    assert youth4work_calls == 1  # India-resolved market queries Youth4work too.
    assert payload["ok"] is True


# --- 6. LLM-supplied provider argument cannot restrict fan-out -----------------


def test_llm_provider_argument_cannot_restrict_fan_out(monkeypatch: Any) -> None:
    adzuna_paths: list[str] = []
    youth4work_calls = 0

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        adzuna_paths.append(request.url.path)
        return httpx.Response(200, json=_adzuna_payload("a-1"))

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(200, json=_youth4work_payload("y-1"))

    registry = _two_provider_registry(adzuna_handler, youth4work_handler)
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    # The LLM tries to narrow the search to a single provider via the tool argument.
    tool_node = ToolNode([search_jobs])
    ai_msg = AIMessage(
        content="",
        tool_calls=[
            {
                "id": "call_search_restrict",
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

    output = tool_node.invoke({"messages": [ai_msg]})
    parsed = json.loads(output["messages"][0].content)

    # Both eligible providers still ran despite the LLM asking for one.
    assert adzuna_paths == ["/v1/api/jobs/in/search/1"]
    assert youth4work_calls == 1
    assert {src["provider"] for src in parsed["sources"]} == {"adzuna", "youth4work"}
    assert parsed["ok"] is True
    assert parsed["deduplicated_count"] == 2


# --- 7. One provider failing does not block the other --------------------------


def test_provider_failure_does_not_prevent_success_from_another() -> None:
    def failing_adzuna_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    youth4work_calls = 0

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(200, json=_youth4work_payload("y-ok-1"))

    registry = _two_provider_registry(failing_adzuna_handler, youth4work_handler)

    payload = execute_search_jobs(query="Data Analyst", location="Bangalore", registry=registry)

    assert payload["ok"] is True
    assert payload["deduplicated_count"] == 1
    assert youth4work_calls == 1
    by_provider = _sources_by_provider(payload)
    assert by_provider["adzuna"]["errors"]
    assert by_provider["adzuna"]["records_retrieved"] == 0
    assert by_provider["youth4work"]["errors"] == []
    assert by_provider["youth4work"]["records_retrieved"] == 1


# --- 8. Human-in-the-loop pause/resume still works -----------------------------


def test_human_in_the_loop_pause_and_resume_still_works(monkeypatch: Any) -> None:
    adzuna_paths: list[str] = []
    youth4work_calls = 0

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        adzuna_paths.append(request.url.path)
        return httpx.Response(
            200,
            json=_adzuna_payload("a-hitl-1", company="Acme Analytics", location="Bangalore"),
        )

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(
            200,
            json=_youth4work_payload("y-hitl-1", company="Beta Insights", city="Bangalore"),
        )

    registry = _two_provider_registry(adzuna_handler, youth4work_handler)
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    def tool_agent(messages: list[Any]) -> AIMessage:
        if isinstance(messages[-1], ToolMessage):
            return AIMessage(content="Fetched postings after clarification.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "tc-hitl-1",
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
            is_clear=False,
            ambiguities=["Role is broad", "Which city in India?"],
            clarifying_questions=["Which role/discipline?", "Which city?"],
            reasoning="Ambiguous request.",
        ),
        tool_agent_fn=tool_agent,
    )

    graph = build_graph(
        llm=fake_llm,
        checkpointer=MemorySaver(),
        min_postings=1,
        max_retries=1,
    )
    config = {"configurable": {"thread_id": "test-hitl-fanout"}}

    paused = graph.invoke(
        {"hiring_request": HiringRequest(role="Analyst", location="India")},
        config=config,
    )
    assert "__interrupt__" in paused
    assert len(paused["__interrupt__"][0].value["questions"]) == 2
    # Nothing may be fetched before the human answers.
    assert adzuna_paths == []
    assert youth4work_calls == 0

    resumed = graph.invoke(
        Command(resume={"discipline": "Data Analyst", "city": "Bangalore"}),
        config=config,
    )

    assert "__interrupt__" not in resumed
    assert resumed["search_plan"].country_code == "in"
    assert adzuna_paths == ["/v1/api/jobs/in/search/1"]
    assert youth4work_calls == 1
    assert len(resumed["postings"]) == 2
    assert {src["provider"] for src in resumed["source_metadata"]} == {"adzuna", "youth4work"}


# --- Registry-level parity check -----------------------------------------------


def test_registry_search_fans_out_by_default_without_provider_selection() -> None:
    adzuna_paths: list[str] = []

    def adzuna_handler(request: httpx.Request) -> httpx.Response:
        adzuna_paths.append(request.url.path)
        return httpx.Response(200, json=_adzuna_payload("a-1"))

    youth4work_calls = 0

    def youth4work_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal youth4work_calls
        youth4work_calls += 1
        return httpx.Response(200, json=_youth4work_payload("y-1"))

    registry = _two_provider_registry(adzuna_handler, youth4work_handler)

    result = registry.search(ProviderSearchQuery(query="Data Analyst", location="Bangalore"))

    assert adzuna_paths == ["/v1/api/jobs/in/search/1"]
    assert youth4work_calls == 1
    assert {src.provider for src in result.sources} == {"adzuna", "youth4work"}
