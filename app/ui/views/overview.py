"""Overview landing dashboard for Talent Market Scout."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import streamlit as st

from app.ui.components import (
    badge,
    card,
    divider,
    empty_state,
    info_box,
    kpi_row,
    page_header,
)
from app.ui.service import list_saved_runs


def _aggregate_stats(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Return dashboard metrics computed only from actual saved runs."""
    total_postings = 0
    latest_date = None
    locations = set()
    for run in runs:
        metadata = run or {}
        total_postings += int(metadata.get("total_postings") or 0)
        loc = metadata.get("location")
        if loc:
            locations.add(loc)
        generated_at = metadata.get("generated_at")
        if generated_at:
            try:
                dt = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
                if latest_date is None or dt > latest_date:
                    latest_date = dt
            except Exception:
                pass
    return {
        "total_runs": len(runs),
        "total_postings": total_postings,
        "markets_analyzed": len(locations),
        "latest_date": latest_date,
    }


def render() -> None:
    page_header(
        "Talent Market Scout",
        "Evidence-based talent market intelligence for smarter hiring decisions.",
    )

    runs = list_saved_runs()
    stats = _aggregate_stats(runs)

    # Primary CTA
    st.markdown(
        """
        <div style="display:flex; align-items:center; gap:10px; margin-bottom:0.5rem;">
            <span style="font-size:14px; font-weight:600; color:#334155;">Start a new analysis:</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    cta_col, _ = st.columns([1, 5])
    with cta_col:
        if st.button("New Market Analysis", type="primary", use_container_width=True, key="overview_cta"):
            st.session_state.tm_page = "New Analysis"
            st.rerun()
    divider()

    # KPI metrics from real data only
    st.markdown("#### Dashboard metrics")
    latest_label = stats["latest_date"].strftime("%b %d, %Y") if stats["latest_date"] else "—"
    kpi_row([
        ("Total analyses completed", str(stats["total_runs"]), None),
        ("Job postings retrieved", str(stats["total_postings"]), None),
        ("Markets analyzed", str(stats["markets_analyzed"]), None),
        ("Latest analysis date", latest_label, None),
    ])
    divider()

    if not runs:
        clicked = empty_state(
            icon="📭",
            title="No analyses yet",
            body="Run your first market analysis to see hiring demand, salary "
                 "bands, in-demand skills, and a hiring outlook for any role "
                 "and location.",
            button_label="Create your first analysis",
            button_key="overview_create_first",
        )
        if clicked:
            st.session_state.tm_page = "New Analysis"
            st.rerun()
        divider()

    # Recent market analyses
    st.markdown("#### Recent market analyses")
    if runs:
        for run in runs[:5]:
            metadata = run or {}
            role = metadata.get("role") or "—"
            location = metadata.get("location") or "—"
            postings = metadata.get("total_postings") or 0
            status = metadata.get("status") or "unknown"
            run_id = metadata.get("run_id") or ""
            generated_at = metadata.get("generated_at")
            try:
                date_label = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00")).strftime("%b %d, %Y")
            except Exception:
                date_label = str(generated_at)[:10] if generated_at else "—"
            with card(f"{role} — {location}", f"Run ID: {run_id[:12]}..."):
                c1, c2, c3, c4 = st.columns([1.6, 1, 1, 1.4])
                with c1:
                    st.caption(f"Run: {date_label}")
                    st.caption(status.title())
                with c2:
                    badge(f"{postings} posting(s)", kind="neutral")
                with c3:
                    badge(status.title(), kind="medium")
                with c4:
                    if st.button("Open report", key=f"open_{run_id}", use_container_width=True):
                        st.session_state.tm_run_id = run_id
                        st.session_state.tm_page = "Report"
                        st.rerun()
    else:
        info_box("Run an analysis to see your recent market intelligence here.")
    divider()

    # How it works
    with card("How the agent works", "A LangGraph workflow with human-in-the-loop clarification."):
        steps = [
            ("Submit your request", "Enter the job role, location, seniority, work mode, and currency."),
            ("Clarity check", "Gemini assesses whether the request is specific enough to search."),
            ("Clarify (when needed)", "If ambiguous, you answer targeted questions on the same thread."),
            ("Search & normalize", "Real job postings are retrieved via the configured Jobs API and deduplicated."),
            ("Analyze", "Deterministic analytics compute demand, compensation, skills, confidence, and outlook."),
            ("Market report", "A client-ready JSON and Markdown report is saved for export."),
        ]
        for step_title, step_body in steps:
            st.markdown(f"**{step_title}.** {step_body}")
