"""Reports History page: browse and open saved run artifacts from disk."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from app.ui.components import badge, card, divider, empty_state, page_header
from app.ui.service import get_run_artifacts, list_saved_runs


def _format_date(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y %H:%M")
    except Exception:
        return str(iso)[:16]


def render() -> None:
    page_header(
        "Reports History",
        "Previously saved market analyses, read from output/runs/ on disk.",
    )

    runs = list_saved_runs()
    divider()

    if not runs:
        clicked = empty_state(
            icon="📁",
            title="No saved reports",
            body="Run a market analysis to generate a report. Completed runs are "
                 "saved automatically to output/runs/<run_id>/ and appear here.",
            button_label="Create your first analysis",
            button_key="history_create_first",
        )
        if clicked:
            st.session_state.tm_page = "New Analysis"
            st.rerun()
        return

    st.markdown(f"**{len(runs)} saved run(s)** (newest first)")
    divider()

    for run in runs:
        metadata = run or {}
        run_id = metadata.get("run_id") or ""
        role = metadata.get("role") or "—"
        location = metadata.get("location") or "—"
        total_postings = metadata.get("total_postings") or 0
        status = metadata.get("status") or "unknown"
        generated_at = metadata.get("generated_at")

        # Enrich with confidence/outlook from brief.json when available.
        confidence = "—"
        outlook_label = "—"
        artifacts = get_run_artifacts(run_id)
        if artifacts and artifacts.get("brief"):
            brief = artifacts["brief"]
            confidence = "Low"
            for _insight in brief.get("insights") or []:
                if _insight.get("confidence"):
                    confidence = _insight["confidence"]
                    break
            outlook_label = (brief.get("hiring_outlook") or {}).get("label") or "—"

        with card(f"{role} — {location}", f"Run ID: {run_id[:12]}..."):
            c1, c2, c3, c4, c5 = st.columns([1.7, 1.1, 1, 1, 1.2])
            with c1:
                st.markdown(f"**{_format_date(generated_at)}**")
                st.caption(status.title())
            with c2:
                badge(str(total_postings) + " postings", kind="neutral")
            with c3:
                badge(confidence, kind={"High": "high", "Medium": "medium", "Low": "low"}.get(confidence, "neutral"))
            with c4:
                badge(outlook_label, kind={
                    "Favourable": "favourable",
                    "Competitive": "competitive",
                    "Hard to fill": "hard",
                }.get(outlook_label, "neutral"))
            with c5:
                if st.button("Open report", key=f"hist_open_{run_id}", use_container_width=True):
                    st.session_state.tm_run_id = run_id
                    st.session_state.tm_page = "Report"
                    st.rerun()
