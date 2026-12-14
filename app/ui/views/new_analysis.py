"""New Analysis page: hiring request form, graph execution, and HITL clarification."""

from __future__ import annotations

from typing import Any

import streamlit as st

from app.ui.components import (
    badge,
    card,
    clarification_panel,
    divider,
    error_box,
    kpi_row,
    page_header,
    progress_panel,
    source_links,
)
from app.ui.service import (
    completed_stages,
    resume_analysis,
    start_analysis,
)

WORK_MODES = [
    ("Any", "unspecified"),
    ("Remote", "remote"),
    ("Hybrid", "hybrid"),
    ("On-site", "onsite"),
]


def _answer_key_for_question(question: str) -> str:
    """Derive a meaningful answer key from a clarifying question."""
    q = question.lower()
    if any(tok in q for tok in ("discipline", "role", "engineering", "type of", "which role")):
        return "discipline"
    if any(tok in q for tok in ("city", "location", "where", "which city", "state", "region", "area")):
        return "city"
    if any(tok in q for tok in ("seniority", "level", "years of experience", "junior", "senior")):
        return "seniority"
    if any(tok in q for tok in ("work mode", "arrangement", "remote", "hybrid", "on-site", "onsite")):
        return "work_mode"
    return f"answer_{question[:20]}"


def _render_form() -> None:
    """Render the hiring request form."""
    page_header(
        "New Analysis",
        "Request a data-driven hiring market analysis for a specific role and location.",
    )

    with st.form("tm_new_analysis_form", clear_on_submit=False):
        st.markdown("#### Role & location")
        c1, c2 = st.columns(2)
        with c1:
            role = st.text_input(
                "Job role *",
                placeholder="e.g. Data Analyst, Software Engineer, Product Manager",
                help="The role you want to hire for. Be specific for better results.",
            )
        with c2:
            location = st.text_input(
                "Location *",
                placeholder="e.g. Bangalore, Austin, London",
                help="City, state, or region where you are hiring.",
            )

        st.markdown("#### Preferences")
        c3, c4, c5 = st.columns(3)
        with c3:
            seniority = st.text_input(
                "Seniority (optional)",
                placeholder="e.g. Senior, Lead, Entry level",
                help="Optional experience level.",
            )
        with c4:
            work_mode_label = st.selectbox(
                "Work mode (optional)",
                options=[label for label, _ in WORK_MODES],
                index=0,
                help="Preferred work arrangement.",
            )
        with c5:
            currency = st.text_input(
                "Currency (optional)",
                placeholder="e.g. INR, USD",
                help="3-letter ISO currency code for salary benchmarking.",
                max_chars=3,
            )

        submitted = st.form_submit_button(
            "Generate Market Report",
            type="primary",
            use_container_width=True,
        )

    if not submitted:
        return

    # Validation.
    errors = []
    if not role or not role.strip():
        errors.append("Job role is required.")
    if not location or not location.strip():
        errors.append("Location is required.")
    if currency and (len(currency.strip()) != 3):
        errors.append("Currency must be a 3-letter ISO code (e.g. INR, USD).")

    if errors:
        for err in errors:
            error_box(err)
        return

    work_mode_code = dict(WORK_MODES)[work_mode_label]

    # Persist form inputs and start the run on a fresh thread.
    st.session_state.tm_form_data = {
        "role": role.strip(),
        "location": location.strip(),
        "seniority": seniority.strip() or None,
        "work_mode": work_mode_code,
        "currency": currency.strip().upper() or None,
    }
    st.session_state.tm_thread_id = None  # fresh thread
    st.session_state.tm_run_status = "running"
    st.session_state.tm_run_state = None
    st.session_state.tm_interrupt_payload = None
    st.session_state.tm_run_error = None
    st.session_state.tm_run_id = None
    st.rerun()


def _render_running(form_data: dict[str, Any]) -> None:
    """Run the graph and surface genuine progress/status."""
    page_header("New Analysis", "Running your market analysis...")

    thread_id = st.session_state.tm_thread_id

    with st.status("Agent is working...", expanded=True) as status:
        st.write("Starting LangGraph workflow on thread " + (thread_id or "(new)"))
        result = start_analysis(
            role=form_data["role"],
            location=form_data["location"],
            seniority=form_data["seniority"],
            work_mode=form_data["work_mode"],
            currency=form_data["currency"],
            target_postings=50,
            thread_id=thread_id,
        )
        status.update(label="Analysis finished", state="complete")

    st.session_state.tm_run_status = result["status"]
    st.session_state.tm_run_state = result.get("state")
    st.session_state.tm_thread_id = result.get("thread_id") or thread_id
    st.session_state.tm_interrupt_payload = result.get("interrupt_payload")
    st.session_state.tm_run_error = result.get("message")
    st.session_state.tm_run_id = None
    if result["status"] == "complete":
        state = result.get("state") or {}
        st.session_state.tm_run_id = state.get("run_id")
    st.rerun()


def _render_clarifying() -> None:
    """Render the human-in-the-loop clarification panel.

    When the user submits answers, resumes the same LangGraph thread immediately.
    """
    page_header("New Analysis", "Clarification needed")

    payload = st.session_state.tm_interrupt_payload or {}
    questions = payload.get("questions") or []
    ambiguities = payload.get("ambiguities") or []

    with card("We need a little more information", "The agent needs a few details before searching."):
        if ambiguities:
            st.markdown("**Ambiguities detected:**")
            for a in ambiguities:
                st.markdown(f"- {a}")

    answers = clarification_panel(questions, key_prefix="tm_clarify")

    if answers:
        # Map generic answer keys (answer_1, answer_2, ...) to meaningful keys.
        mapped: dict[str, str] = {}
        for idx, question in enumerate(questions, start=1):
            generic_key = f"answer_{idx}"
            if generic_key in answers:
                mapped[_answer_key_for_question(question)] = answers[generic_key]

        thread_id = st.session_state.tm_thread_id
        result = resume_analysis(thread_id=thread_id, answers=mapped)
        st.session_state.tm_run_status = result["status"]
        st.session_state.tm_run_state = result.get("state")
        st.session_state.tm_interrupt_payload = result.get("interrupt_payload")
        st.session_state.tm_run_error = result.get("message")
        if result["status"] == "complete":
            state = result.get("state") or {}
            st.session_state.tm_run_id = state.get("run_id")
        st.rerun()
        return

    c1, c2 = st.columns([1, 4])
    with c1:
        if st.button("Cancel", key="tm_clarify_cancel"):
            st.session_state.tm_run_status = "idle"
            st.session_state.tm_interrupt_payload = None
            st.rerun()


def _render_complete(form_data: dict[str, Any]) -> None:
    """Render the completed run summary and link to the report."""
    page_header("Analysis complete", "Your market report is ready.")
    state = st.session_state.tm_run_state or {}
    run_id = st.session_state.tm_run_id

    postings = state.get("postings") or []
    analytics = state.get("market_analytics")
    total_postings = len(postings) if postings else (analytics.get("total_postings") if analytics else 0)
    confidence = state.get("confidence_level") or "—"
    outlook = state.get("hiring_outlook")
    outlook_label = outlook.label if outlook else "—"

    kpi_row([
        ("Role", form_data.get("role", "—"), None),
        ("Location", form_data.get("location", "—"), None),
        ("Postings retrieved", str(total_postings), None),
    ])
    c1, c2, c3 = st.columns(3)
    with c1:
        badge(confidence, kind=confidence.lower() if confidence in ("High", "Medium", "Low") else "neutral")
    with c2:
        badge(outlook_label, kind="favourable" if outlook_label == "Favourable" else ("competitive" if outlook_label == "Competitive" else "hard"))
    with c3:
        badge("Completed", kind="neutral")

    divider()

    # Progress panel reflecting actual backend state.
    reached = completed_stages(state)
    progress_panel(reached)

    divider()

    st.markdown("#### Next step")
    st.write("Open the full market report to view the executive summary, compensation, skills, and hiring outlook.")
    c1, _ = st.columns([1, 5])
    with c1:
        if st.button("View full report", type="primary", key="tm_view_report", use_container_width=True):
            st.session_state.tm_page = "Report"
            st.session_state.tm_run_id = run_id
            st.rerun()

    # Show source coverage.
    source_metadata = state.get("source_metadata") or []
    if source_metadata:
        divider()
        with card("Data sources", "Provider coverage for this run."):
            source_links(source_metadata)


def _render_error() -> None:
    """Render an error state with retry option."""
    page_header("Analysis failed", "The agent encountered an error.")
    error_box(st.session_state.tm_run_error or "Unknown error.")
    st.write("No API keys or secrets are included in this message.")
    c1, c2 = st.columns([1, 4])
    with c1:
        if st.button("Try again", key="tm_retry", type="primary"):
            st.session_state.tm_run_status = "idle"
            st.session_state.tm_run_error = None
            st.rerun()


def render() -> None:
    status = st.session_state.tm_run_status

    if status == "idle":
        _render_form()
    elif status == "running":
        form_data = st.session_state.get("tm_form_data")
        if not form_data:
            st.session_state.tm_run_status = "idle"
            st.rerun()
            return
        _render_running(form_data)
    elif status == "clarifying":
        _render_clarifying()
    elif status == "complete":
        form_data = st.session_state.get("tm_form_data")
        _render_complete(form_data or {})
    elif status == "error":
        _render_error()
