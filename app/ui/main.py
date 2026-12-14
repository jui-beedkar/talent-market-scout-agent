"""Talent Market Scout — Streamlit application entry point.

Wires together the premium UI pages and the existing LangGraph backend without
duplicating business logic. The compiled graph, checkpointer, and active thread
live in Streamlit session state so interrupt/resume works on the same thread.
"""

from __future__ import annotations

import streamlit as st

from app.ui.components import inject_styles
from app.ui.views import about, history, new_analysis, overview, report
from app.ui.service import get_registered_providers

# All renderable pages keyed by page id.
PAGE_MAP = {
    "Overview": overview,
    "New Analysis": new_analysis,
    "Report": report,
    "Reports History": history,
    "About": about,
}

# Only these appear in the sidebar navigation. "Report" is reached
# programmatically after completing an analysis or from Reports History.
NAV_PAGES = ["Overview", "New Analysis", "Reports History", "About"]


def _init_session_state() -> None:
    """Initialize Streamlit session state defaults."""
    defaults = {
        # Last sidebar navigation choice (one of NAV_PAGES).
        "tm_nav": "Overview",
        # Page to render. Can be "Report" (programmatic) or any NAV_PAGES item.
        "tm_page": "Overview",
        "tm_thread_id": None,
        "tm_run_status": "idle",  # idle | running | clarifying | complete | error
        "tm_run_state": None,
        "tm_interrupt_payload": None,
        "tm_run_id": None,
        "tm_run_error": None,
        "tm_form_data": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _sidebar_nav() -> str:
    """Render the compact premium sidebar and return the selected nav item."""
    providers = get_registered_providers()
    providers_html = ", ".join(providers) if providers else "none configured"

    with st.sidebar:
        st.markdown(
            '<div class="tm-sidebar tm-sidebar-inner">',
            unsafe_allow_html=True,
        )
        # Brand block
        st.markdown(
            """
            <div class="tm-brand">
                <div class="tm-brand-icon">R</div>
                <div>
                    <div class="tm-brand-name">Talent Market Scout</div>
                    <div class="tm-brand-desc">AI-powered talent market intelligence.</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Navigation (only the 4 user-facing items)
        st.markdown('<div class="tm-nav">', unsafe_allow_html=True)
        selected = st.radio(
            "Navigation",
            NAV_PAGES,
            index=NAV_PAGES.index(st.session_state.tm_nav) if st.session_state.tm_nav in NAV_PAGES else 0,
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)

        # Subtle provider status area
        st.markdown(
            f"""
            <div class="tm-sidebar-status">
                <span class="tm-status-title">Data provider</span>
                <span class="tm-status-value">{providers_html}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("</div>", unsafe_allow_html=True)
    return selected


def main() -> None:
    st.set_page_config(
        page_title="Talent Market Scout",
        page_icon="🎯",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    inject_styles()
    _init_session_state()

    selected = _sidebar_nav()

    # If the user clicked a nav item, navigate there (leaving the Report page).
    if selected != st.session_state.tm_nav:
        st.session_state.tm_nav = selected
        st.session_state.tm_page = selected
        st.rerun()

    # Determine page to render: "Report" takes precedence when set programmatically.
    page_id = st.session_state.tm_page
    if page_id not in PAGE_MAP:
        page_id = st.session_state.tm_nav

    page = PAGE_MAP[page_id]
    page.render()


if __name__ == "__main__":
    main()
