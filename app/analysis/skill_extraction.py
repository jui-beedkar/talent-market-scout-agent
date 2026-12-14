"""LLM-based skill extraction and normalization (Milestone 3).

Uses Gemini to extract and normalize relevant professional skills from job
posting descriptions. Postings are processed in batches of at most 200;
results are merged by posting ID. Final frequency calculations are done in
Python (see :mod:`app.analysis.analytics`).

Missing descriptions and malformed LLM responses are handled gracefully:
no job descriptions or skills are invented when only a partial listing is
available.
"""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.schemas import JobPosting

MAX_BATCH_SIZE = 200


class _PostingSkills(BaseModel):
    """Skills extracted for a single posting by the LLM."""

    posting_id: str = Field(min_length=1, description="The posting's unique id.")
    skills: list[str] = Field(
        default_factory=list,
        description="Normalized professional skills mentioned or clearly implied.",
    )


class _SkillsBatchResult(BaseModel):
    """Structured LLM output for one batch of postings."""

    results: list[_PostingSkills] = Field(
        default_factory=list,
        description="One result per posting in the batch.",
    )


def _chunks(items: list[Any], size: int) -> list[list[Any]]:
    """Split a list into consecutive chunks of at most ``size`` items."""
    return [items[i : i + size] for i in range(0, len(items), size)]


def _build_extraction_prompt(batch: list[JobPosting]) -> list:
    """Build the system + user messages for a skill-extraction batch."""
    lines = [
        "You are a recruiting data analyst extracting professional skills from job postings.",
        "For each posting below, return its posting_id and a list of skills:",
        "- Extract only skills explicitly mentioned or clearly implied in the title, company, or description.",
        "- Normalize equivalent names to standard forms (e.g. 'js' -> 'JavaScript', 'python' -> 'Python', 'react' -> 'React').",
        "- Do NOT invent skills. If a posting has no usable description or no identifiable skills, return an empty list.",
        "- Count each skill at most once per posting (the caller deduplicates).",
        "- Return one result object per posting, keyed by posting_id.",
        "",
        "Postings:",
    ]
    for posting in batch:
        description = (posting.description or "").strip()
        snippet = description[:1200] if description else "(no description provided)"
        lines.append(
            f"\n---\nposting_id: {posting.posting_id}\n"
            f"title: {posting.title}\n"
            f"company: {posting.company or '(unspecified)'}\n"
            f"location: {posting.location or '(unspecified)'}\n"
            f"description: {snippet}"
        )
    return [
        SystemMessage(content="\n".join(lines[:8])),
        HumanMessage(content="\n".join(lines[8:])),
    ]


def _call_batch(
    structured_llm: Any,
    batch: list[JobPosting],
) -> dict[str, list[str]]:
    """Invoke the LLM on a single batch and return posting_id -> skills."""
    messages = _build_extraction_prompt(batch)
    try:
        result = structured_llm.invoke(messages)
    except Exception:  # noqa: BLE001 - degrade gracefully on LLM failure
        return {posting.posting_id: [] for posting in batch}

    if not isinstance(result, _SkillsBatchResult):
        try:
            result = _SkillsBatchResult.model_validate(result)
        except Exception:  # noqa: BLE001 - malformed response
            return {posting.posting_id: [] for posting in batch}

    skills_by_id: dict[str, list[str]] = {}
    seen_ids = set()
    for item in result.results or []:
        pid = item.posting_id
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        cleaned = [s.strip() for s in (item.skills or []) if s and s.strip()]
        # Deduplicate case-insensitively within a posting.
        seen_lower: set[str] = set()
        deduped: list[str] = []
        for skill in cleaned:
            key = skill.lower()
            if key not in seen_lower:
                seen_lower.add(key)
                deduped.append(skill)
        skills_by_id[pid] = deduped

    # Ensure every posting in the batch has an entry (missing = no skills found).
    for posting in batch:
        skills_by_id.setdefault(posting.posting_id, [])
    return skills_by_id


def extract_skills_with_llm(
    llm: BaseChatModel,
    postings: list[JobPosting],
    *,
    batch_size: int = MAX_BATCH_SIZE,
) -> dict[str, list[str]]:
    """Extract and normalize skills from posting descriptions using Gemini.

    Parameters
    ----------
    llm:
        A chat model (e.g. Gemini) supporting ``with_structured_output`` and
        ``bind_tools``-free structured invocation.
    postings:
        Job postings to analyze. Postings without a description are still
        included (with title/company context) but yield empty skills when
        nothing is identifiable.
    batch_size:
        Maximum postings per LLM call. Must be between 1 and 200. Batches
        larger than 200 are split automatically.

    Returns
    -------
    dict
        Mapping of posting_id -> list of normalized skills. Every input
        posting id is present as a key; postings with no extractable skills
        map to an empty list.
    """
    if not postings:
        return {}

    effective_batch_size = max(1, min(int(batch_size), MAX_BATCH_SIZE))
    structured_llm = llm.with_structured_output(_SkillsBatchResult)

    merged: dict[str, list[str]] = {}
    for batch in _chunks(list(postings), effective_batch_size):
        batch_result = _call_batch(structured_llm, batch)
        merged.update(batch_result)

    return merged
