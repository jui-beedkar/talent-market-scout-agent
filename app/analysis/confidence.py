"""Transparent confidence assessment (Milestone 3).

Produces one of High / Medium / Low with a supporting reason for every
rating. Confidence reflects posting count, source coverage, recency and
completeness, salary disclosure availability, and whether the sample
represents the requested market.

A two-posting sample is never rated High.
"""

from __future__ import annotations

from typing import Any

from app.schemas import ConfidenceLevel

# Score thresholds mapped to confidence levels.
_HIGH_THRESHOLD = 70
_MEDIUM_THRESHOLD = 40


def assess_confidence(
    analytics: Any,
    request: Any,
    source_metadata: list[dict[str, Any]],
    min_postings_threshold: int,
) -> tuple[ConfidenceLevel, str]:
    """Assess market-analysis confidence and return (level, reason).

    Factors weighed:
      * Number of relevant postings (sample size).
      * Data source coverage (coverage limitations lower confidence).
      * Recency and completeness (dates, locations present).
      * Salary disclosure availability.
      * Whether the sample represents the requested market.
    """
    total = getattr(analytics, "total_postings", 0) or 0
    compensation = getattr(analytics, "compensation", None)
    recency_counts = getattr(analytics, "recency_counts", {}) or {}

    reasons: list[str] = []
    score = 0

    # --- 1. Sample size ----------------------------------------------------
    if total == 0:
        return "Low", (
            "No postings retrieved for the requested market. Confidence is Low "
            "because there is no data to analyze."
        )
    if total <= 2:
        # Explicit guard: a two-posting sample is never High confidence.
        score += 5
        reasons.append(
            f"Only {total} posting(s) retrieved; sample too small for reliable analysis."
        )
    elif total >= min_postings_threshold:
        score += 30
        reasons.append(f"{total} postings retrieved, meeting the {min_postings_threshold}-posting threshold.")
    elif total >= 10:
        score += 18
        reasons.append(f"{total} postings retrieved (below the {min_postings_threshold}-posting target).")
    else:
        score += 8
        reasons.append(f"Only {total} postings retrieved; small sample limits reliability.")

    # --- 2. Source coverage ------------------------------------------------
    coverage_limited = any(
        bool(src.get("coverage_limited")) for src in (source_metadata or [])
    )
    providers = {str(src.get("provider", "unknown")) for src in (source_metadata or [])}
    if coverage_limited:
        score -= 10
        reasons.append(
            "One or more providers reported a coverage limitation for the requested market."
        )
    elif len(providers) >= 1:
        score += 5
        reasons.append(f"Data sourced from provider(s): {', '.join(sorted(providers))}.")
    else:
        reasons.append("No provider metadata recorded.")

    # --- 3. Recency --------------------------------------------------------
    undated = recency_counts.get("undated", 0)
    recent = recency_counts.get("0-7 days", 0) + recency_counts.get("8-30 days", 0)
    if total:
        recent_share = recent / total
        if recent_share >= 0.6 and undated == 0:
            score += 15
            reasons.append("Most postings are recent (within 30 days) and dated.")
        elif recent_share >= 0.3:
            score += 8
            reasons.append("A moderate share of postings are recent (within 30 days).")
        else:
            score += 2
            reasons.append("Few recent postings; market signal may be stale.")
        if undated:
            reasons.append(f"{undated} posting(s) lack a date, reducing recency confidence.")

    # --- 4. Completeness (locations and skills) ---------------------------
    top_employers = getattr(analytics, "top_employers", []) or []
    top_skills = getattr(analytics, "top_skills", []) or []
    employer_share = (len(top_employers) / total) if total else 0
    if employer_share >= 0.5:
        score += 10
        reasons.append("Employer information is well populated across postings.")
    elif employer_share >= 0.2:
        score += 5
        reasons.append("Employer information is partially populated.")
    else:
        reasons.append("Employer information is sparse.")

    if top_skills:
        score += 5
        reasons.append(f"{len(top_skills)} distinct skill(s) identified across postings.")
    else:
        reasons.append("No skills identified; skill signal is absent.")

    # --- 5. Salary disclosure ---------------------------------------------
    if compensation:
        share = getattr(compensation, "disclosed_share", 0.0) or 0.0
        disclosed_count = getattr(compensation, "disclosed_comparable_count", 0) or 0
        missing = getattr(compensation, "missing_salary_count", 0) or 0
        if share >= 0.5 and disclosed_count >= 5:
            score += 15
            reasons.append("Salary disclosure is strong; compensation statistics are reliable.")
        elif share >= 0.2 or disclosed_count >= 1:
            score += 8
            reasons.append("Some employer-disclosed salaries available for compensation context.")
        elif missing == total:
            score += 0
            reasons.append("No salary data available; compensation cannot be assessed.")
        else:
            reasons.append("Salary disclosure is limited.")

    # --- 6. Market representativeness -------------------------------------
    # Simple heuristic: if the sample is non-empty and not coverage-limited, treat as representative.
    if coverage_limited:
        score -= 5
        reasons.append("Sample may not represent the full requested market due to provider coverage limits.")
    else:
        score += 5
        reasons.append("Sample is scoped to the requested market.")

    # --- Map score to level -----------------------------------------------
    level: ConfidenceLevel
    if score >= _HIGH_THRESHOLD and total > 2:
        level = "High"
    elif score >= _MEDIUM_THRESHOLD:
        level = "Medium"
    else:
        level = "Low"

    # A two-posting (or smaller) sample is never High confidence.
    if total <= 2:
        level = "Low"

    reason = "; ".join(reasons) if reasons else "No specific confidence factors identified."
    return level, reason
