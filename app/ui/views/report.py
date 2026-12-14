"""Market intelligence report page (Sections A-H)."""

from __future__ import annotations

from typing import Any

import streamlit as st

from app.ui.components import (
    badge,
    card,
    divider,
    error_box,
    info_box,
    kpi_row,
    metric_card,
    page_header,
    render_postings_table,
    salary_disclaimer,
    source_links,
)
from app.ui.service import artifact_bytes, get_run_artifacts


def _outlook_badge_kind(label: str) -> str:
    return {
        "Favourable": "favourable",
        "Competitive": "competitive",
        "Hard to fill": "hard",
    }.get(label, "neutral")


def _confidence_badge_kind(level: str) -> str:
    return {"High": "high", "Medium": "medium", "Low": "low"}.get(level, "neutral")


def _first_disclosed_band(analytics: dict[str, Any] | None) -> dict[str, Any] | None:
    if not analytics:
        return None
    compensation = analytics.get("compensation") or {}
    bands = compensation.get("disclosed_bands") or []
    return bands[0] if bands else None


def render() -> None:
    run_id = st.session_state.get("tm_run_id")
    if not run_id:
        st.session_state.tm_page = "Overview"
        st.rerun()
        return

    artifacts = get_run_artifacts(run_id)
    if not artifacts:
        error_box(f"Run '{run_id[:12]}...' artifacts not found on disk.")
        if st.button("Back to history", key="tm_report_back_hist"):
            st.session_state.tm_page = "Reports History"
            st.rerun()
        return

    metadata = artifacts.get("metadata") or {}
    brief = artifacts.get("brief") or {}
    analytics = artifacts.get("analytics") or {}
    postings = artifacts.get("postings") or []
    transcript = artifacts.get("transcript") or {}

    role = brief.get("role") or metadata.get("role") or "—"
    location = brief.get("location") or metadata.get("location") or "—"
    generated_at = brief.get("generated_at") or metadata.get("generated_at") or ""

    page_header("Market Report", f"{role} in {location}")
    st.caption(f"Generated {generated_at} · Run ID: {run_id[:12]}...")

    # --- A. Executive summary ---------------------------------------------
    with card("A. Executive Summary", "Role, target location, and high-level findings."):
        summary = brief.get("summary") or "No summary available."
        st.write(summary)

        outlook = brief.get("hiring_outlook") or {}
        outlook_label = outlook.get("label") or "—"
        outlook_reason = outlook.get("reason") or ""
        total_postings = int(analytics.get("total_postings") or len(postings) or 0)

        # Confidence level lives on each insight (they all share the run's level).
        confidence_level = "Low"
        for _insight in brief.get("insights") or []:
            if _insight.get("confidence"):
                confidence_level = _insight["confidence"]
                break

        kpi_row([
            ("Role", role, None),
            ("Location", location, None),
            ("Total postings retrieved", str(total_postings), None),
            ("Hiring outlook", outlook_label, None),
        ])
        c1, c2 = st.columns(2)
        with c1:
            badge(confidence_level, kind=_confidence_badge_kind(confidence_level))
        with c2:
            badge(outlook_label, kind=_outlook_badge_kind(outlook_label))

        st.markdown("**Hiring outlook reasoning.**")
        st.write(outlook_reason or "No reasoning recorded.")

    divider()

    # --- B. Talent Demand --------------------------------------------------
    with card("B. Talent Demand", "Employer and recency distribution from retrieved postings."):
        c1, c2, c3 = st.columns(3)
        with c1:
            metric_card("Employers", str(len(analytics.get("top_employers") or [])))
        with c2:
            metric_card("Total postings", str(total_postings))
        with c3:
            recency = analytics.get("recency_counts") or {}
            dated = sum(v for k, v in recency.items() if k != "undated")
            metric_card("Dated postings", str(dated))

        top_employers = analytics.get("top_employers") or []
        if top_employers:
            st.markdown("#### Employer distribution")
            emp_data = {e["company"]: e["posting_count"] for e in top_employers[:10]}
            st.bar_chart(emp_data)
        else:
            info_box("No employer data available.")

        recency_counts = analytics.get("recency_counts") or {}
        if recency_counts:
            st.markdown("#### Recency distribution")
            st.bar_chart(recency_counts)
        else:
            info_box("No recency data available.")

    divider()

    # --- C. Compensation Insights ------------------------------------------
    with card("C. Compensation Insights", "Employer-disclosed salary bands, never mixed across currencies or periods."):
        compensation = analytics.get("compensation") or {}
        band = _first_disclosed_band(analytics)

        if not band:
            st.markdown(
                '<div class="tm-card"><div class="tm-card-header">'
                '<div class="tm-card-title">Compensation Insights</div></div>'
                '<p style="color:#475569;">Insufficient salary data</p>'
                '<p style="color:#64748b; font-size: 13px;">No employer-disclosed salaries with known currency '
                'and period are available for this market. Compensation bands are omitted rather than estimated.</p>'
                '</div>',
                unsafe_allow_html=True,
            )
        else:
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                metric_card("Median", f"{band.get('currency', '')} {band.get('median_value', 0):,.0f}")
            with c2:
                metric_card("Minimum", f"{band.get('min_value', 0):,.0f}")
            with c3:
                metric_card("Q1", f"{band.get('p25_value', 0):,.0f}")
            with c4:
                metric_card("Q3 / Max", f"{band.get('p75_value', 0):,.0f} / {band.get('max_value', 0):,.0f}")

            c5, c6 = st.columns(2)
            with c5:
                metric_card("Period", str(band.get("period", "—")).title())
            with c6:
                metric_card("Currency", band.get("currency", "—"))

            disclosed_share = float(compensation.get("disclosed_share") or 0.0)
            metric_card("Salary disclosure rate", f"{disclosed_share:.0%}", "of postings")

            st.caption(
                f"Band: {band.get('currency', '')} {band.get('period', '—')} "
                f"({band.get('salary_kind', 'disclosed')}) across {band.get('posting_count', 0)} posting(s)."
            )
            if compensation.get("notes"):
                for note in compensation["notes"]:
                    st.caption(f"• {note}")

    salary_disclaimer()
    divider()

    # --- D. Most Requested Skills ------------------------------------------
    with card("D. Most Requested Skills", "Top skills and how many postings mention each."):
        top_skills = analytics.get("top_skills") or []
        if top_skills:
            c1, c2 = st.columns([2, 3])
            with c1:
                skill_data = {s["skill"]: s["posting_count"] for s in top_skills[:10]}
                st.bar_chart(skill_data)
            with c2:
                st.markdown("#### Skills summary")
                for s in top_skills[:10]:
                    st.markdown(
                        f"- **{s['skill']}** — {s['posting_count']} posting(s) "
                        f"({s.get('share_of_postings', 0):.0%} of postings)"
                    )
                if len(top_skills) > 10:
                    st.caption(f"+ {len(top_skills) - 10} more skill(s).")
        else:
            info_box("No skills were identified across the retrieved postings.")

    divider()

    # --- E. Hiring Outlook --------------------------------------------------
    with card("E. Hiring Outlook", "Exactly one of: Favourable, Competitive, or Hard to fill."):
        st.markdown(f"### {outlook_label}")
        badge(outlook_label, kind=_outlook_badge_kind(outlook_label))
        st.write(outlook_reason or "No reasoning recorded.")

    divider()

    # --- F. Confidence and Evidence ----------------------------------------
    with card("F. Confidence and Evidence", "Confidence level, explanation, and source attribution."):
        c1, c2, c3 = st.columns(3)
        with c1:
            badge(confidence_level, kind=_confidence_badge_kind(confidence_level))
        with c2:
            metric_card("Postings analyzed", str(total_postings))
        with c3:
            src_meta = transcript.get("source_metadata") or []
            providers = sorted({str(s.get("provider", "unknown")) for s in src_meta})
            metric_card("Providers", ", ".join(providers) if providers else "none")

        st.markdown("**Explanation.**")
        st.write(
            "Confidence reflects posting count, source coverage, recency/completeness, "
            "salary disclosure, and market representativeness. "
            + ("A two-posting (or smaller) sample is never rated High." if total_postings <= 2 else "")
        )

        st.markdown("**Data limitations.**")
        limitations = analytics.get("sample_limitations") or []
        if limitations:
            for lim in limitations:
                st.markdown(f"- {lim}")
        else:
            st.write("No specific limitations recorded.")

        st.markdown("**Source attribution.**")
        source_links(src_meta)

    divider()

    # --- G. Recommendations ------------------------------------------------
    with card("G. Recommendations", "Actionable hiring guidance grounded in the retrieved data."):
        recommendations = brief.get("recommendations") or {}
        st.markdown(f"**Suggested title:** {recommendations.get('suggested_title') or role}")
        st.markdown(f"**Salary band guidance:** {recommendations.get('salary_band_guidance') or 'No salary guidance available.'}")
        lead_skills = recommendations.get("lead_skills") or []
        if lead_skills:
            st.markdown(f"**Lead skills:** {', '.join(lead_skills)}")

    divider()

    # --- H. Data Sources and Limitations -----------------------------------
    with card("H. Data Sources and Limitations", "Provider coverage and what the data can and cannot say."):
        src_meta = transcript.get("source_metadata") or []
        if src_meta:
            source_links(src_meta)
        else:
            info_box("No source metadata recorded.")
        st.markdown(
            "No data is fabricated: missing salary, date, or location fields are excluded rather "
            "than inferred. Currencies and salary periods are never mixed. Employer-disclosed and "
            "API-predicted salaries are kept separate. Demand and outlook are inferred only from "
            "postings for the requested role and location."
        )

    divider()

    # --- Job postings table ------------------------------------------------
    with card("Job Postings Table", "Retrieved postings with clickable source links."):
        if postings:
            render_postings_table(postings)
        else:
            info_box(
                "No job postings were retrieved for this market. This means the configured "
                "provider returned no results for the requested role and location — it does not "
                "imply that no jobs exist in the market."
            )

    # Export downloads.
    divider()
    with card("Export", "Download the actual saved artifacts for this run."):
        c1, c2, c3 = st.columns(3)
        with c1:
            brief_bytes = artifact_bytes(run_id, "brief.json")
            if brief_bytes:
                st.download_button(
                    "Download JSON report",
                    data=brief_bytes,
                    file_name=f"{run_id}_brief.json",
                    mime="application/json",
                    use_container_width=True,
                )
            else:
                st.button("Download JSON report", disabled=True, use_container_width=True)
        with c2:
            md_bytes = artifact_bytes(run_id, "brief.md")
            if md_bytes:
                st.download_button(
                    "Download Markdown report",
                    data=md_bytes,
                    file_name=f"{run_id}_brief.md",
                    mime="text/markdown",
                    use_container_width=True,
                )
            else:
                st.button("Download Markdown report", disabled=True, use_container_width=True)
        with c3:
            postings_bytes = artifact_bytes(run_id, "postings.json")
            if postings_bytes and postings:
                st.download_button(
                    "Download postings (JSON)",
                    data=postings_bytes,
                    file_name=f"{run_id}_postings.json",
                    mime="application/json",
                    use_container_width=True,
                )
            else:
                st.button("Download postings (JSON)", disabled=True, use_container_width=True)
