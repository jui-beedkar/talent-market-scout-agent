"""Hiring outlook assessment (Milestone 3).

Produces exactly one of ``Favourable``, ``Competitive``, or ``Hard to fill``
with a reason supported by retrieved evidence. When evidence is insufficient
(zero postings, low confidence, or coverage limitations), the reason states
that the outlook is provisional or cannot be reliably determined.

Demand is never inferred from unrelated postings.
"""

from __future__ import annotations

from typing import Any

from app.schemas import HiringOutlook, HiringOutlookLabel


def assess_outlook(
    analytics: Any,
    confidence_level: str,
    request: Any,
) -> HiringOutlook:
    """Assess the hiring outlook for the requested market.

    Parameters
    ----------
    analytics:
        Computed :class:`MarketAnalytics` (may reflect zero postings).
    confidence_level:
        Confidence level from :func:`app.analysis.confidence.assess_confidence`.
    request:
        The original hiring request (role / location context).
    """
    total = getattr(analytics, "total_postings", 0) or 0
    top_employers = getattr(analytics, "top_employers", []) or []
    top_skills = getattr(analytics, "top_skills", []) or []
    compensation = getattr(analytics, "compensation", None)
    role = getattr(request, "role", "the requested role")
    location = getattr(request, "location", "the requested location")

    employer_count = len(top_employers)
    disclosed_count = (
        getattr(compensation, "disclosed_comparable_count", 0) if compensation else 0
    )

    # --- Zero postings: cannot determine, provisional ---------------------
    if total == 0:
        return HiringOutlook(
            label="Hard to fill",
            reason=(
                f"No job postings were retrieved for {role} in {location}. "
                "The hiring outlook cannot be reliably determined from zero "
                "postings and is provisional. Demand may be low, or the "
                "requested market may not be covered by the available provider."
            ),
        )

    # --- Low confidence: provisional ---------------------------------------
    if confidence_level == "Low":
        return HiringOutlook(
            label="Hard to fill",
            reason=(
                f"Only {total} posting(s) found for {role} in {location} with "
                "low analysis confidence. The outlook is provisional: there is "
                "insufficient evidence to reliably determine market demand."
            ),
        )

    # --- Evidence-based classification -------------------------------------
    if total >= 15 and employer_count >= 5:
        label: HiringOutlookLabel = "Favourable"
        reason = (
            f"Healthy hiring signal for {role} in {location}: {total} posting(s) "
            f"across {employer_count} employer(s), with {len(top_skills)} skill(s) "
            f"in demand. Employer demand is broad enough that candidates have "
            f"options, indicating a favourable hiring market."
        )
    elif total >= 8 and employer_count >= 3:
        label = "Competitive"
        reason = (
            f"Moderate hiring signal for {role} in {location}: {total} posting(s) "
            f"across {employer_count} employer(s). Demand exists but the employer "
            f"base is limited, so the market is competitive rather than open."
        )
    else:
        label = "Hard to fill"
        reason = (
            f"Weak hiring signal for {role} in {location}: {total} posting(s) "
            f"across {employer_count} employer(s). Few employers are actively "
            f"hiring for this role, which may indicate a hard-to-fill market "
            f"or low demand."
        )

    # Add salary-disclosure context when available.
    if compensation and disclosed_count:
        reason += (
            f" {disclosed_count} employer-disclosed salary band(s) are available "
            "for compensation benchmarking."
        )

    return HiringOutlook(label=label, reason=reason)
