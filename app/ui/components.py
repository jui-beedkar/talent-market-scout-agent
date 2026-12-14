"""Reusable UI components for the Talent Market Scout dashboard."""

from __future__ import annotations

from typing import Any, Iterable

import streamlit as st

from app.ui.styles import CSS


def inject_styles() -> None:
    """Inject the custom premium CSS into the Streamlit app."""
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str) -> None:
    """Render a consistent page header."""
    st.markdown(f'<div class="tm-page-title">{title}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="tm-page-subtitle">{subtitle}</div>', unsafe_allow_html=True)


def divider() -> None:
    """Render a subtle section divider."""
    st.markdown('<hr class="tm-divider">', unsafe_allow_html=True)


def metric_card(label: str, value: str, delta: str | None = None) -> None:
    """Render a single KPI card."""
    delta_html = f'<div class="tm-kpi-delta">{delta}</div>' if delta else ""
    st.markdown(
        f"""
        <div class="tm-kpi">
            <div class="tm-kpi-label">{label}</div>
            <div class="tm-kpi-value">{value}</div>
            {delta_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def kpi_row(items: list[tuple[str, str, str | None]]) -> None:
    """Render a row of KPI cards. items: list of (label, value, delta)."""
    cols = st.columns(len(items))
    for col, (label, value, delta) in zip(cols, items):
        with col:
            metric_card(label, value, delta)


def badge(label: str, kind: str = "neutral") -> None:
    """Render a small status badge."""
    kind_map = {
        "high": "tm-badge-high",
        "medium": "tm-badge-medium",
        "low": "tm-badge-low",
        "favourable": "tm-badge-favourable",
        "competitive": "tm-badge-competitive",
        "hard": "tm-badge-hard",
        "neutral": "tm-badge-medium",
    }
    css_class = kind_map.get(kind, "tm-badge-medium")
    st.markdown(
        f'<span class="tm-badge {css_class}">{label}</span>',
        unsafe_allow_html=True,
    )


def card(title: str, subtitle: str | None = None):
    """Render a card container and return it as a context manager.

    Usage:
        with card("Title", "Subtitle"):
            st.write("Content")

    The title is rendered exactly once, inside ``card()``. The returned
    container supports the ``with`` protocol so callers can nest content.
    """
    container = st.container(border=True)
    with container:
        st.markdown(f"**{title}**")
        if subtitle:
            st.caption(subtitle)
    return container


def empty_state(icon: str, title: str, body: str, button_label: str, button_key: str) -> bool:
    """Render a centered empty state. Returns True if the button was clicked."""
    st.markdown(
        f"""
        <div class="tm-empty">
            <div class="tm-empty-icon">{icon}</div>
            <div style="font-size: 20px; font-weight: 600; color: var(--tm-text); margin-bottom: 6px;">
                {title}
            </div>
            <div style="font-size: 15px; color: var(--tm-text-muted); max-width: 440px; margin: 0 auto 1.2rem auto; line-height: 1.55;">
                {body}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    return st.button(button_label, key=button_key, use_container_width=True)


def clarification_panel(questions: list[str], key_prefix: str = "clarify") -> dict[str, str]:
    """Render a human-in-the-loop clarification panel.

    Returns a dict of answers keyed by question index, only non-empty answers,
    when the submit button is clicked.
    """
    st.markdown('<div class="tm-clarify">', unsafe_allow_html=True)
    st.markdown("### We need a little more information")
    st.markdown(
        "The agent assessed your request as ambiguous and needs a few details before "
        "searching the job market. Please answer below, then submit to continue the "
        "analysis on the same thread."
    )
    answers: dict[str, str] = {}
    for idx, question in enumerate(questions, start=1):
        st.markdown(
            f'<div class="tm-clarify-question"><span class="tm-q-label">{idx}.</span> {question}</div>',
            unsafe_allow_html=True,
        )
        value = st.text_input(
            label=f"Answer {idx}",
            label_visibility="collapsed",
            placeholder="Type your answer here...",
            key=f"{key_prefix}_answer_{idx}",
        )
        if value.strip():
            answers[f"answer_{idx}"] = value.strip()
    submitted = st.button(
        "Submit Answers & Continue",
        key=f"{key_prefix}_submit",
        type="primary",
        use_container_width=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)
    return answers if submitted else {}


def progress_panel(stages: list[dict[str, str]]) -> None:
    """Render a workflow progress panel.

    stages: list of {"label": str, "status": "pending"|"active"|"done"}.
    """
    st.markdown("### Analysis progress")
    for stage in stages:
        status = stage.get("status", "pending")
        dot_cls = "tm-stage-dot"
        label_cls = "tm-stage-label"
        if status == "done":
            dot_cls += " tm-done"
            label_cls += " tm-done"
        elif status == "active":
            dot_cls += " tm-active"
        st.markdown(
            f"""
            <div class="tm-stage">
                <div class="{dot_cls}"></div>
                <div class="{label_cls}">{stage['label']}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def salary_disclaimer() -> None:
    """Render the compensation data-handling disclaimer."""
    st.markdown(
        '<div class="tm-salary-note">'
        "<strong>Compensation handling:</strong> Currencies and salary periods are never "
        "mixed. Unknown-period salaries are excluded from period-specific statistics. "
        "Employer-disclosed and API-predicted salaries are kept separate. If no "
        "comparable salary data exists, compensation sections are shown as unavailable "
        "rather than estimated."
        "</div>",
        unsafe_allow_html=True,
    )


def render_postings_table(postings: Iterable[dict[str, Any]]) -> None:
    """Render the job postings table with clickable source links."""
    import pandas as pd

    rows = []
    for p in postings:
        url = p.get("url")
        title = p.get("title") or "Untitled"
        title_cell = f'<a href="{url}" target="_blank" rel="noopener">{title}</a>' if url else title
        rows.append({
            "Job title": title_cell,
            "Employer": p.get("company") or "—",
            "Location": p.get("location") or "—",
            "Experience": p.get("experience_years") or "—",
            "Skills": ", ".join(p.get("skills") or []) or "—",
            "Posted": p.get("posted_raw") or "—",
            "Source": p.get("source") or "—",
        })

    if not rows:
        st.info("No job postings to display.")
        return

    df = pd.DataFrame(rows)
    st.write(df.to_html(escape=False, index=False), unsafe_allow_html=True)


def source_links(metadata: list[dict[str, Any]]) -> None:
    """Render provider coverage / source metadata as badges."""
    if not metadata:
        return
    for src in metadata:
        provider = src.get("provider", "unknown")
        limited = bool(src.get("coverage_limited"))
        records = src.get("records_retrieved", 0)
        label = f"{provider} ({records} record(s))"
        if limited:
            label += " · coverage limited"
        kind = "hard" if limited else "medium"
        badge(label, kind=kind)


def error_box(message: str, title: str = "Error") -> None:
    """Render a redacted error box (no secrets exposed)."""
    st.error(f"**{title}:** {message}")


def info_box(message: str) -> None:
    """Render an informational box."""
    st.info(message)
