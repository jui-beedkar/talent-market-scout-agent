"""Final market brief generation (Milestone 3).

Builds a :class:`MarketBrief` from analytics, confidence, and outlook, and
writes both ``brief.json`` and ``brief.md``. The brief is honest about
limitations: an unsupported market with zero postings still produces a
useful report explaining why no analysis can be made.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.schemas import (
    ConfidenceLevel,
    HiringOutlook,
    HiringRecommendation,
    MarketBrief,
    MarketInsight,
    SalaryBandStats,
)

DEFAULT_OUTPUT_DIR = Path("output")


def _format_currency_amount(value: float | None) -> str:
    if value is None:
        return "unspecified"
    return f"{value:,.0f}"


def _band_line(band: SalaryBandStats) -> str:
    return (
        f"- {band.currency} {band.period} ({band.salary_kind}): "
        f"min {_format_currency_amount(band.min_value)}, "
        f"Q1 {_format_currency_amount(band.p25_value)}, "
        f"median {_format_currency_amount(band.median_value)}, "
        f"Q3 {_format_currency_amount(band.p75_value)}, "
        f"max {_format_currency_amount(band.max_value)} "
        f"across {band.posting_count} posting(s)."
    )


def generate_brief(
    analytics: Any,
    confidence_level: ConfidenceLevel,
    confidence_reason: str,
    outlook: HiringOutlook,
    request: Any,
    llm_skills: dict[str, list[str]] | None,
    source_metadata: list[dict[str, Any]],
    run_notes: list[str],
    *,
    resolved_role: str | None = None,
    resolved_location: str | None = None,
) -> MarketBrief:
    """Build the final :class:`MarketBrief` from analysis outputs."""
    role = resolved_role or getattr(request, "role", "the requested role")
    location = resolved_location or getattr(request, "location", "the requested location")
    total = getattr(analytics, "total_postings", 0) or 0
    compensation = getattr(analytics, "compensation", None)
    top_skills = getattr(analytics, "top_skills", []) or []
    top_employers = getattr(analytics, "top_employers", []) or []

    run_notes = list(run_notes or [])
    llm_skills = llm_skills or {}

    # --- Executive summary (2-3 sentences) ---------------------------------
    if total == 0:
        summary = (
            f"No job postings were retrieved for {role} in {location}. "
            "Because the market returned zero postings, no salary, skill, or "
            "demand analysis can be computed. This brief documents the coverage "
            "limitation and recommends verifying the role, location, or provider."
        )
    else:
        disclosed_share = getattr(compensation, "disclosed_share", 0.0) if compensation else 0.0
        summary = (
            f"This brief covers {total} job posting(s) for {role} in {location}. "
            f"Employer-disclosed salary coverage is {disclosed_share:.0%} of postings, "
            f"and {len(top_skills)} distinct skill(s) were identified across the sample."
        )
        if top_employers:
            lead_employer = top_employers[0]
            summary += (
                f" The most active employer is {lead_employer.company} "
                f"({lead_employer.posting_count} posting(s))."
            )

    # --- Insights -----------------------------------------------------------
    insights: list[MarketInsight] = []

    if total == 0:
        insights.append(
            MarketInsight(
                statement="No postings retrieved for the requested market.",
                confidence="Low",
                posting_count=0,
                evidence_note=(
                    "The search returned zero postings, so no market demand, "
                    "compensation, or skill analysis can be produced."
                ),
            )
        )
    else:
        # Demand insight
        employer_count = len(top_employers)
        insights.append(
            MarketInsight(
                statement=(
                    f"{total} posting(s) across {employer_count} employer(s) "
                    f"for {role} in {location}."
                ),
                confidence=confidence_level,
                posting_count=total,
                evidence_note=(
                    "Demand insight is based solely on retrieved postings for "
                    "the requested role and location; no unrelated postings are used."
                ),
            )
        )

        # Compensation insight
        if compensation:
            disclosed = getattr(compensation, "disclosed_comparable_count", 0)
            predicted = getattr(compensation, "predicted_count", 0)
            missing = getattr(compensation, "missing_salary_count", 0)
            if disclosed:
                bands = getattr(compensation, "disclosed_bands", []) or []
                band_text = "; ".join(_band_line(b) for b in bands[:3])
                insights.append(
                    MarketInsight(
                        statement=(
                            f"{disclosed} employer-disclosed salary band(s) with known "
                            f"currency and period are available for benchmarking."
                        ),
                        confidence=confidence_level,
                        posting_count=disclosed,
                        evidence_note=band_text or "No band-level statistics computed.",
                    )
                )
            elif predicted:
                insights.append(
                    MarketInsight(
                        statement=(
                            f"{predicted} API-predicted salary(s) are available, "
                            "but no employer-disclosed bands with known currency/period."
                        ),
                        confidence="Medium",
                        posting_count=predicted,
                        evidence_note=(
                            "Predicted salaries are estimates only; treat as directional."
                        ),
                    )
                )
            elif missing == total:
                insights.append(
                    MarketInsight(
                        statement="No salary data is available for any posting.",
                        confidence="Low",
                        posting_count=0,
                        evidence_note=(
                            "Compensation cannot be benchmarked because every posting "
                            "omits salary information."
                        ),
                    )
                )

        # Top skills insight
        if top_skills:
            skill_summary = ", ".join(
                f"{s.skill} ({s.posting_count} posting(s))" for s in top_skills[:6]
            )
            insights.append(
                MarketInsight(
                    statement=f"Top skills: {skill_summary}.",
                    confidence=confidence_level,
                    posting_count=total,
                    evidence_note=(
                        "Each skill is counted at most once per posting; equivalent "
                        "names are normalized where a safe alias exists."
                    ),
                )
            )

        # Recency insight
        recency_counts = getattr(analytics, "recency_counts", {}) or {}
        undated = recency_counts.get("undated", 0)
        if undated == total:
            insights.append(
                MarketInsight(
                    statement="No posting dates are available; recency cannot be assessed.",
                    confidence="Low",
                    posting_count=total,
                    evidence_note="All postings lack a created_at timestamp.",
                )
            )

    if not insights:
        insights.append(
            MarketInsight(
                statement="No analytical insights could be derived.",
                confidence="Low",
                posting_count=total,
                evidence_note="Insufficient data to generate insights.",
            )
        )

    # --- Recommendations ---------------------------------------------------
    if total == 0:
        recommendations = HiringRecommendation(
            suggested_title=role,
            salary_band_guidance=(
                "No salary band can be recommended: zero postings were retrieved, "
                "so no compensation evidence exists for this market."
            ),
            lead_skills=[],
        )
    else:
        lead_skills = [s.skill for s in top_skills[:5]]
        if compensation and getattr(compensation, "disclosed_comparable_count", 0):
            bands = getattr(compensation, "disclosed_bands", []) or []
            primary = bands[0] if bands else None
            if primary:
                guidance = (
                    f"Recommended salary band guidance: {primary.currency} "
                    f"{_format_currency_amount(primary.median_value)} median "
                    f"({_format_currency_amount(primary.min_value)}–"
                    f"{_format_currency_amount(primary.max_value)}) per {primary.period}, "
                    f"based on {primary.posting_count} disclosed posting(s)."
                )
            else:
                guidance = (
                    "Employer-disclosed salaries exist but no band-level statistics "
                    "were computed; recommend confirming compensation with employers directly."
                )
        elif compensation and getattr(compensation, "predicted_count", 0):
            guidance = (
                "Only API-predicted salaries are available; no employer-disclosed "
                "salary band can be recommended. Validate compensation with employers."
            )
        else:
            guidance = (
                "No salary data is available; a salary band cannot be recommended "
                "for this market."
            )
        recommendations = HiringRecommendation(
            suggested_title=role,
            salary_band_guidance=guidance,
            lead_skills=lead_skills,
        )

    # --- Run notes ----------------------------------------------------------
    coverage_limited = any(
        bool(src.get("coverage_limited")) for src in (source_metadata or [])
    )
    if coverage_limited:
        providers = ", ".join(
            sorted({str(src.get("provider", "unknown")) for src in (source_metadata or [])})
        ) or "none"
        run_notes.append(
            f"Provider coverage limitation recorded for requested market "
            f"(providers: {providers})."
        )
    if llm_skills:
        extracted_count = sum(1 for v in llm_skills.values() if v)
        run_notes.append(
            f"LLM skill extraction processed {len(llm_skills)} posting(s); "
            f"{extracted_count} had extractable skills from descriptions."
        )
    run_notes.append(f"Brief generated for role='{role}' location='{location}'.")

    return MarketBrief(
        role=role,
        location=location,
        summary=summary,
        insights=insights,
        recommendations=recommendations,
        hiring_outlook=outlook,
        run_notes=run_notes,
    )


# ---------------------------------------------------------------------------
# File writers
# ---------------------------------------------------------------------------

def _brief_to_markdown(brief: MarketBrief, analytics: Any) -> str:
    """Render the brief as Markdown."""
    compensation = getattr(analytics, "compensation", None)
    top_skills = getattr(analytics, "top_skills", []) or []
    limitations = list(getattr(analytics, "sample_limitations", []) or [])

    lines: list[str] = []
    lines.append(f"# Talent Market Brief: {brief.role} in {brief.location}")
    lines.append("")
    lines.append(f"Generated: {brief.generated_at.isoformat()}")
    lines.append("")

    lines.append("## Executive Summary")
    lines.append("")
    lines.append(brief.summary)
    lines.append("")

    lines.append("## Demand Insights")
    lines.append("")
    for insight in brief.insights:
        lines.append(f"- **{insight.statement}** (confidence: {insight.confidence}, "
                     f"postings: {insight.posting_count})")
        lines.append(f"  - {insight.evidence_note}")
    lines.append("")

    lines.append("## Compensation Insights")
    lines.append("")
    if compensation:
        lines.append(f"- Total postings: {compensation.total_postings}")
        lines.append(
            f"- Employer-disclosed, comparable: {compensation.disclosed_comparable_count}"
        )
        lines.append(
            f"- Disclosed, unknown period: {compensation.disclosed_unknown_period_count}"
        )
        lines.append(f"- API-predicted: {compensation.predicted_count}")
        lines.append(f"- Missing salary: {compensation.missing_salary_count}")
        lines.append(
            f"- Disclosure share: {compensation.disclosed_share:.0%} of postings"
        )
        if compensation.disclosed_bands:
            lines.append("- Disclosed salary bands:")
            for band in compensation.disclosed_bands:
                lines.append(f"  {_band_line(band)}")
        if compensation.predicted_bands:
            lines.append("- Predicted salary bands:")
            for band in compensation.predicted_bands:
                lines.append(f"  {_band_line(band)}")
        for note in compensation.notes:
            lines.append(f"- Note: {note}")
    else:
        lines.append("- No compensation data computed.")
    lines.append("")

    lines.append("## Top Skills")
    lines.append("")
    if top_skills:
        lines.append("| Skill | Postings | Share of postings | Variants merged |")
        lines.append("|-------|----------|-------------------|-----------------|")
        for skill in top_skills[:15]:
            variants = ", ".join(skill.variants_merged) or "—"
            lines.append(
                f"| {skill.skill} | {skill.posting_count} | "
                f"{skill.share_of_postings:.0%} | {variants} |"
            )
    else:
        lines.append("- No skills identified.")
    lines.append("")

    lines.append("## Confidence Assessment")
    lines.append("")
    lines.append("Confidence levels are expressed within each Demand Insight (per-insight "
                 "confidence) and in the Hiring Outlook reason below. See 'Limitations "
                 "and Assumptions' for sample caveats.")
    lines.append("")

    lines.append("## Hiring Outlook")
    lines.append("")
    lines.append(f"- Label: {brief.hiring_outlook.label}")
    lines.append(f"- Reason: {brief.hiring_outlook.reason}")
    lines.append("")

    lines.append("## Recommendations")
    lines.append("")
    lines.append(f"- Suggested title: {brief.recommendations.suggested_title}")
    lines.append(f"- Salary band guidance: {brief.recommendations.salary_band_guidance}")
    if brief.recommendations.lead_skills:
        lines.append(f"- Lead skills: {', '.join(brief.recommendations.lead_skills)}")
    else:
        lines.append("- Lead skills: none identified")
    lines.append("")

    lines.append("## Sources and Run Notes")
    lines.append("")
    if brief.run_notes:
        for note in brief.run_notes:
            lines.append(f"- {note}")
    else:
        lines.append("- No run notes recorded.")
    lines.append("")

    lines.append("## Limitations and Assumptions")
    lines.append("")
    if limitations:
        for limitation in limitations:
            lines.append(f"- {limitation}")
    else:
        lines.append("- No specific limitations recorded.")
    lines.append("")
    lines.append(
        "- No data is fabricated: missing salary, date, or location fields are "
        "excluded rather than inferred. Currencies and salary periods are never mixed."
    )
    lines.append(
        "- Employer-disclosed, API-predicted, and unspecified salaries are kept separate."
    )
    lines.append(
        "- Demand and outlook are inferred only from postings for the requested role "
        "and location."
    )
    lines.append("")

    return "\n".join(lines)


def write_brief_json(brief: MarketBrief, path: Path | str) -> Path:
    """Write the brief as JSON and return the path written."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(brief.model_dump_json(indent=2), encoding="utf-8")
    return out


def write_brief_markdown(brief: MarketBrief, path: Path | str, analytics: Any) -> Path:
    """Write the brief as Markdown and return the path written."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_brief_to_markdown(brief, analytics), encoding="utf-8")
    return out


def write_brief_files(
    brief: MarketBrief,
    analytics: Any,
    output_dir: Path | str = DEFAULT_OUTPUT_DIR,
) -> tuple[Path, Path]:
    """Write both brief.json and brief.md into ``output_dir``.

    Returns the (json_path, md_path) tuple.
    """
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = write_brief_json(brief, directory / "brief.json")
    md_path = write_brief_markdown(brief, directory / "brief.md", analytics)
    return json_path, md_path
