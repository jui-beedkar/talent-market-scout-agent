"""Tests for the LLM-based skill extraction module (Milestone 3)."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage

from app.analysis.skill_extraction import (
    extract_skills_with_llm,
    _call_batch,
    _PostingSkills,
    _SkillsBatchResult,
)
from app.schemas import JobPosting


def _posting(posting_id: str, description: str | None = "Looking for Python and SQL developers.") -> JobPosting:
    return JobPosting(
        posting_id=posting_id,
        source="youth4work",
        provider_job_id=posting_id,
        title="Data Analyst",
        company="Acme",
        location="Bangalore",
        description=description or "",
        skills=["Python"],
    )


class _FakeSkillLLM:
    """Deterministic double: returns fixed skills for each posting_id found in the prompt."""

    def __init__(self) -> None:
        self.calls: list[Any] = []
        self.batch_sizes: list[int] = []
        self.call_count = 0
        self.fail = False

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "_FakeSkillLLM":
        return self

    def invoke(self, messages: list[Any], **kwargs: Any) -> _SkillsBatchResult:
        self.call_count += 1
        self.calls.append(messages)
        content = ""
        for msg in reversed(messages):
            if isinstance(msg, HumanMessage):
                content = msg.content
                break
        self.batch_sizes.append(content.count("posting_id:"))

        if self.fail:
            raise RuntimeError("simulated LLM failure")

        import re
        ids = re.findall(r"posting_id: (\S+)", content)
        results = [
            _PostingSkills(posting_id=pid, skills=["Python", "SQL"]) for pid in ids
        ]
        return _SkillsBatchResult(results=results)


# ---------------------------------------------------------------------------
# Basic extraction and merge by posting ID
# ---------------------------------------------------------------------------

def test_skill_extraction_basic() -> None:
    llm = _FakeSkillLLM()
    postings = [_posting("p1"), _posting("p2"), _posting("p3")]
    result = extract_skills_with_llm(llm, postings)

    assert set(result.keys()) == {"p1", "p2", "p3"}
    for pid in ("p1", "p2", "p3"):
        assert result[pid] == ["Python", "SQL"]
    assert llm.call_count == 1


def test_skill_extraction_every_posting_present_even_empty() -> None:
    llm = _FakeSkillLLM()
    # One posting with no description -> still present as a key (graceful handling).
    postings = [_posting("p1", description=""), _posting("p2")]
    result = extract_skills_with_llm(llm, postings)
    assert "p1" in result
    assert "p2" in result
    assert result["p2"] == ["Python", "SQL"]


def test_skill_extraction_empty_postings() -> None:
    llm = _FakeSkillLLM()
    assert extract_skills_with_llm(llm, []) == {}


# ---------------------------------------------------------------------------
# Malformed LLM response handled gracefully
# ---------------------------------------------------------------------------

def test_skill_extraction_malformed_response_degrades_gracefully() -> None:
    llm = _FakeSkillLLM()
    llm.fail = True
    postings = [_posting("p1"), _posting("p2")]
    result = extract_skills_with_llm(llm, postings)
    # No crash; every posting present with empty skills.
    assert result == {"p1": [], "p2": []}


# ---------------------------------------------------------------------------
# Batching: more than 200 postings processed in batches of at most 200
# ---------------------------------------------------------------------------

def test_skill_extraction_batching_over_200() -> None:
    llm = _FakeSkillLLM()
    postings = [_posting(f"p{i:03d}") for i in range(250)]
    result = extract_skills_with_llm(llm, postings, batch_size=200)

    assert len(result) == 250
    assert llm.call_count == 2  # 200 + 50
    # Each batch <= 200 postings.
    assert all(size <= 200 for size in llm.batch_sizes)
    assert sum(llm.batch_sizes) == 250
    for pid in result:
        assert result[pid] == ["Python", "SQL"]


def test_skill_extraction_batch_size_capped_at_200() -> None:
    llm = _FakeSkillLLM()
    postings = [_posting(f"p{i:03d}") for i in range(500)]
    extract_skills_with_llm(llm, postings, batch_size=999)
    assert llm.call_count == 3  # ceil(500/200) = 3
    assert all(size <= 200 for size in llm.batch_sizes)


# ---------------------------------------------------------------------------
# _call_batch merge by posting id (dedupe within batch)
# ---------------------------------------------------------------------------

def test_call_batch_merges_by_posting_id() -> None:
    llm = _FakeSkillLLM()
    postings = [_posting("p1"), _posting("p2")]
    result = _call_batch(llm, postings)
    assert result == {"p1": ["Python", "SQL"], "p2": ["Python", "SQL"]}
