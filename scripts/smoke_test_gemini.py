"""Standalone smoke test to verify Gemini model support before building the workflow.

Checks:
1. Basic chat completion
2. Tool calling with bind_tools([search_adzuna_jobs]) using a mock tool (no Adzuna HTTP call)
3. Pydantic v2 structured output via with_structured_output(ClarityAssessment)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI

# Allow running directly via `python scripts/smoke_test_gemini.py` before editable install.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import Settings, get_settings  # noqa: E402
from app.schemas import ClarityAssessment  # noqa: E402


@tool
def search_adzuna_jobs(
    role: str,
    location: str,
    country: str = "us",
    max_days_old: int = 30,
) -> str:
    """Mock Adzuna job search tool for Gemini tool-calling smoke verification."""
    mock_payload = {
        "mock": True,
        "query": {
            "role": role,
            "location": location,
            "country": country,
            "max_days_old": max_days_old,
        },
        "results": [
            {
                "id": "mock-001",
                "title": role,
                "location": location,
                "company": "Example Corp",
            }
        ],
    }
    return json.dumps(mock_payload)


def _extract_text(content: object) -> str:
    """Normalize LangChain message content (string or content blocks) to plain text."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return " ".join(parts).strip()
    return str(content).strip()


def _check_basic_completion(llm: ChatGoogleGenerativeAI) -> tuple[bool, str]:
    response = llm.invoke(
        [HumanMessage(content="Reply with the exact word READY and nothing else.")]
    )
    text = _extract_text(response.content)
    if not text:
        return False, "Model returned an empty response."
    return True, f"Received response: {text[:80]!r}"


def _check_tool_calling(llm: ChatGoogleGenerativeAI) -> tuple[bool, str]:
    llm_with_tools = llm.bind_tools([search_adzuna_jobs])
    response = llm_with_tools.invoke(
        [
            HumanMessage(
                content=(
                    "Call the search_adzuna_jobs tool to search for 'Data Analyst' jobs "
                    "in 'Bangalore' with country='in' and max_days_old=30."
                )
            )
        ]
    )
    tool_calls = getattr(response, "tool_calls", None) or []
    if not tool_calls:
        return False, (
            "Model did not emit any tool_calls. "
            f"Raw content preview: {_extract_text(response.content)[:120]!r}"
        )

    matching = [tc for tc in tool_calls if tc.get("name") == "search_adzuna_jobs"]
    if not matching:
        names = [tc.get("name") for tc in tool_calls]
        return False, f"Expected tool 'search_adzuna_jobs', got {names}."

    first_call = matching[0]
    args = first_call.get("args", {})
    mock_result = search_adzuna_jobs.invoke(args)
    return True, f"Model emitted tool_call args={args}; mock tool returned {len(mock_result)} chars."


def _check_structured_output(llm: ChatGoogleGenerativeAI) -> tuple[bool, str]:
    structured_llm = llm.with_structured_output(ClarityAssessment)
    result = structured_llm.invoke(
        [
            HumanMessage(
                content=(
                    "Assess whether this hiring request is clear or ambiguous: "
                    "role='Engineer', location='Texas'. "
                    "If ambiguous, set is_clear=False and provide 1 to 3 clarifying_questions."
                )
            )
        ]
    )
    if not isinstance(result, ClarityAssessment):
        return False, f"Expected ClarityAssessment instance, got {type(result).__name__}."
    if result.is_clear:
        return False, (
            "Expected is_clear=False for ambiguous request 'Engineer, Texas', "
            f"but got is_clear=True (reasoning={result.reasoning!r})."
        )
    return True, (
        f"ClarityAssessment valid (is_clear={result.is_clear}, "
        f"questions={len(result.clarifying_questions)}): {result.clarifying_questions}"
    )


def main() -> int:
    settings: Settings = get_settings()
    print(f"Configured GEMINI_MODEL: {settings.gemini_model}")

    try:
        api_key = settings.require_gemini_api_key()
    except ValueError as exc:
        print(f"[FAIL] Configuration: {exc}")
        return 1

    llm = ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=api_key,
        temperature=settings.gemini_temperature,
        timeout=settings.gemini_timeout_seconds,
        max_retries=1,
    )

    checks = [
        ("1. Basic Gemini chat completion", _check_basic_completion),
        ("2. Tool calling (bind_tools)", _check_tool_calling),
        ("3. Pydantic structured output (with_structured_output)", _check_structured_output),
    ]

    failures = 0
    for label, fn in checks:
        try:
            passed, detail = fn(llm)
        except Exception as exc:  # noqa: BLE001
            passed = False
            safe_error = settings.redact_secrets(f"{type(exc).__name__}: {exc}")
            detail = (
                f"{safe_error}. If '{settings.gemini_model}' is unavailable or unsupported "
                "on your account, update GEMINI_MODEL in .env and re-run."
            )

        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {label} -> {detail}")
        if not passed:
            failures += 1

    if failures:
        print(f"\nSmoke test finished with {failures} failure(s).")
        return 1

    print("\nAll 3 Gemini capability checks PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
