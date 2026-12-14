"""Mocked tests for ProviderRegistry and the search_jobs LangChain @tool."""

from __future__ import annotations

import json
from typing import Any

import httpx
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.prebuilt import ToolNode

from app.providers.base import (
    JobProvider,
    ProviderError,
    ProviderSearchMetadata,
    ProviderSearchQuery,
    ProviderSearchResult,
)
from app.providers.registry import ProviderRegistry
from app.providers.youth4work import Youth4workProvider
from app.schemas import JobPosting
from app.tools.jobs import execute_search_jobs, search_jobs


class _StubSecondProvider(JobProvider):
    name = "stub_board"

    def search(self, query: ProviderSearchQuery) -> ProviderSearchResult:
        return ProviderSearchResult(
            postings=[
                JobPosting(
                    posting_id="stub_board:55",
                    source="stub_board",
                    provider_job_id="55",
                    title=query.query,
                    company="Acme Analytics",
                    location=query.location,
                    url="https://stub.example/55",
                )
            ],
            metadata=ProviderSearchMetadata(
                provider="stub_board",
                page=query.page,
                has_more=False,
                records_retrieved=1,
                pages_fetched=1,
            ),
        )


def test_registry_supports_multiple_providers_and_cross_provider_dedupe() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "10",
                        "title": "Data Analyst",
                        "company": "Acme Analytics",
                        "city": "Bangalore",
                        "url": "https://y4w.example/10",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    y4w = Youth4workProvider(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(y4w)
    registry.register(_StubSecondProvider())

    payload = execute_search_jobs(
        query="Data Analyst",
        location="Bangalore",
        provider="all",
        registry=registry,
    )

    assert payload["ok"] is True
    assert payload["raw_count"] == 2
    assert payload["deduplicated_count"] == 1
    assert payload["duplicates_removed"] == 1
    assert len(payload["sources"]) == 2
    sources = payload["postings"][0]["source_attributions"]
    assert {s["source"] for s in sources} == {"youth4work", "stub_board"}


def test_search_jobs_tool_executes_via_langgraph_tool_node(monkeypatch: Any) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "y4w-7",
                        "title": "Data Analyst",
                        "company": "Test Co",
                        "city": "Bangalore",
                        "type": "Full Time",
                        "experienceYears": "2",
                        "skills": ["SQL", "Python"],
                        "government": False,
                        "posted": "2026-12-11",
                        "url": "https://www.youth4work.com/jobs/y4w-7",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "hasMore": False,
            },
        )

    y4w = Youth4workProvider(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(y4w)
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    tool_node = ToolNode([search_jobs])
    ai_msg = AIMessage(
        content="",
        tool_calls=[
            {
                "id": "call_search_1",
                "name": "search_jobs",
                "args": {
                    "query": "Data Analyst",
                    "location": "Bangalore",
                    "country": "in",
                    "provider": "youth4work",
                    "page": 1,
                    "limit": 10,
                },
                "type": "tool_call",
            }
        ],
    )

    output = tool_node.invoke({"messages": [ai_msg]})
    tool_messages = output["messages"]
    assert len(tool_messages) == 1
    assert isinstance(tool_messages[0], ToolMessage)

    parsed = json.loads(tool_messages[0].content)
    assert parsed["ok"] is True
    assert parsed["deduplicated_count"] == 1
    assert parsed["sources"][0]["provider"] == "youth4work"
    assert parsed["sources"][0]["has_more"] is False
    assert parsed["postings"][0]["posting_id"] == "youth4work:y4w-7"
    assert parsed["postings"][0]["salary_period"] == "unknown"


def test_search_jobs_handles_provider_failure_gracefully(monkeypatch: Any) -> None:
    class _FailingProvider(JobProvider):
        name = "youth4work"

        def search(self, query: ProviderSearchQuery) -> ProviderSearchResult:
            raise ProviderError(self.name, "Simulated timeout", retryable=True)

    registry = ProviderRegistry(default_provider="youth4work")
    registry.register(_FailingProvider())
    monkeypatch.setattr("app.tools.jobs.get_default_registry", lambda: registry)

    raw_json = search_jobs.invoke(
        {"query": "Data Analyst", "location": "Bangalore", "provider": "youth4work"}
    )
    parsed = json.loads(raw_json)
    assert parsed["ok"] is False
    assert parsed["deduplicated_count"] == 0
    assert parsed["sources"][0]["errors"] == ["Simulated timeout"]
