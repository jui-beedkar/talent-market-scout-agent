"""About the Agent page: architecture explained for hiring managers."""

from __future__ import annotations

import streamlit as st

from app.ui.components import card, divider, page_header
from app.ui.service import get_registered_providers


def render() -> None:
    page_header(
        "About",
        "How Talent Market Scout works, in plain language.",
    )

    with card("What Talent Market Scout does"):
        st.write(
            "Talent Market Scout is an AI-powered hiring intelligence agent. It helps hiring teams "
            "answer: How many employers are hiring for this role in this city? What skills are most in "
            "demand? What salary bands should we budget? Is this market favourable, competitive, or "
            "hard to fill? It retrieves live job postings, analyzes them, and produces a "
            "client-ready market report grounded in real job-market evidence."
        )

    divider()

    with card("How the workflow operates"):
        st.write(
            "Every analysis follows the same evidence-based steps. You submit a hiring request, and an "
            "AI-powered clarity check decides whether the role and location are specific enough to "
            "search. If not, the agent pauses and asks you clarifying questions. Once clear, it plans "
            "the search, retrieves real job postings through the configured Jobs API, normalizes and "
            "deduplicates them, then computes market analytics. Finally it assigns a confidence level "
            "and a hiring outlook, and writes a market report."
        )
        steps = [
            "Hiring request",
            "Clarity assessment",
            "Human clarification (when needed)",
            "Search planning",
            "Jobs API retrieval",
            "Posting normalization",
            "Market analytics",
            "Confidence assessment",
            "Hiring outlook",
            "Final market report",
        ]
        st.write(" → ".join(steps))

    divider()

    with card("How human clarification works"):
        st.write(
            "When a request is ambiguous (for example “Engineer in Texas”), the workflow pauses using "
            "LangGraph's interrupt mechanism. You see the agent's actual questions and answer them in "
            "the interface. Submitting your answers resumes the exact same analysis thread — nothing "
            "is restarted and your original request is never lost."
        )

    divider()

    with card("How job postings are retrieved"):
        providers = get_registered_providers()
        st.write(
            "Job postings are retrieved through a Jobs API integrated as a LangChain tool. The agent "
            "decides when to call it based on your clarified request. The provider registry enforces "
            "geographic coverage, so if a provider does not cover your requested market, the report "
            "states that limitation rather than returning irrelevant results. Configured provider(s): "
            + ", ".join(providers) + "."
        )

    divider()

    with card("How market metrics are calculated"):
        st.write(
            "All analytics are computed deterministically from real, deduplicated postings — no data is "
            "invented. Currencies and salary periods are never mixed. Unknown-period salaries are "
            "excluded from period-specific statistics. Employer-disclosed and API-predicted salaries "
            "are kept separate. Missing fields are excluded rather than inferred."
        )

    divider()

    with card("How confidence and hiring outlook are determined"):
        st.write(
            "Confidence is rated High, Medium, or Low with a supporting reason, based on posting count, "
            "source coverage, recency, salary disclosure, and market representativeness. A small sample "
            "(two postings or fewer) is never rated High. The hiring outlook is exactly one of "
            "Favourable, Competitive, or Hard to fill, and is marked provisional when evidence is thin. "
            "When salary data is unavailable, the report says so instead of showing a fabricated chart."
        )

    divider()

    with card("Technology stack"):
        st.write(
            "Talent Market Scout is built with Python, LangGraph (StateGraph with checkpointing for "
            "human-in-the-loop), LangChain, Google Gemini (clarity assessment, tool use, and skill "
            "extraction), Pydantic (structured validation), and Streamlit (this interface)."
        )
