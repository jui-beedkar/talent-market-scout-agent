"""Deterministic market analytics for job postings (Milestone 3).

All calculations are pure Python over deduplicated :class:`JobPosting`
records. No data is fabricated: missing salary, date, or location fields
are excluded rather than inferred.

Currencies and salary periods are never mixed. Each compensation band is
computed for a single ``(currency, period, salary_kind)`` tuple.
Employer-disclosed, API-predicted, and unspecified salaries are kept
separate. Unknown salary periods are excluded from period-specific
statistics.

Skill frequencies count each normalized skill at most once per posting.
Equivalent skill names are normalized only where a safe alias mapping
exists.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from app.schemas import (
    CompensationSummary,
    EmployerCount,
    JobPosting,
    MarketAnalytics,
    SalaryBandStats,
    SkillCount,
    SalaryKind,
)

DEFAULT_NOW = datetime.now(timezone.utc)

# ---------------------------------------------------------------------------
# Skill normalization
# ---------------------------------------------------------------------------

# Safe, conservative aliases for equivalent skill names. Keys are lowercase
# raw forms; values are the canonical display form. Skills not present here
# are left as-is (stripped) so nothing is over-normalized.
_SKILL_ALIASES: dict[str, str] = {
    # JavaScript / TypeScript
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ecmascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    # Python
    "py": "Python",
    "python": "Python",
    "python3": "Python",
    # Databases
    "sql": "SQL",
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "mysql": "MySQL",
    "mongodb": "MongoDB",
    "mongo": "MongoDB",
    "redis": "Redis",
    "elasticsearch": "Elasticsearch",
    "es": "Elasticsearch",
    # Frontend frameworks
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "reactnative": "React Native",
    "react native": "React Native",
    "vue": "Vue.js",
    "vuejs": "Vue.js",
    "vue.js": "Vue.js",
    "angular": "Angular",
    "svelte": "Svelte",
    # Backend / runtimes
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "django": "Django",
    "flask": "Flask",
    "fastapi": "FastAPI",
    "spring": "Spring",
    "spring boot": "Spring Boot",
    "rails": "Ruby on Rails",
    "ruby on rails": "Ruby on Rails",
    # Compiled languages
    "cpp": "C++",
    "c++": "C++",
    "cplusplus": "C++",
    "c#": "C#",
    "csharp": "C#",
    "c sharp": "C#",
    "dotnet": ".NET",
    ".net": ".NET",
    "asp.net": "ASP.NET",
    "java": "Java",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "go": "Go",
    "golang": "Go",
    "rust": "Rust",
    "php": "PHP",
    "ruby": "Ruby",
    "r": "R",
    "scala": "Scala",
    # Cloud
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "GCP",
    "google cloud": "GCP",
    "google cloud platform": "GCP",
    "azure": "Azure",
    "microsoft azure": "Azure",
    # DevOps / containers
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "docker": "Docker",
    "containers": "Docker",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "continuous integration": "CI/CD",
    "terraform": "Terraform",
    "ansible": "Ansible",
    "jenkins": "Jenkins",
    # Data / AI / ML
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "ai": "AI",
    "artificial intelligence": "AI",
    "nlp": "NLP",
    "natural language processing": "NLP",
    "computer vision": "Computer Vision",
    "cv": "Computer Vision",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "scipy": "SciPy",
    "sklearn": "Scikit-Learn",
    "scikit-learn": "Scikit-Learn",
    "tensorflow": "TensorFlow",
    "pytorch": "PyTorch",
    "keras": "Keras",
    "spark": "Apache Spark",
    "apache spark": "Apache Spark",
    "hadoop": "Hadoop",
    "kafka": "Apache Kafka",
    # Design / product
    "ui": "UI/UX",
    "ux": "UI/UX",
    "ui/ux": "UI/UX",
    "user interface": "UI/UX",
    "user experience": "UI/UX",
    "figma": "Figma",
    "adobe xd": "Adobe XD",
    # Testing
    "selenium": "Selenium",
    "cypress": "Cypress",
    "jest": "Jest",
    "mocha": "Mocha",
    "pytest": "Pytest",
    "junit": "JUnit",
    "tdd": "TDD",
    "test-driven": "TDD",
    "bdd": "BDD",
    # Office / productivity
    "excel": "Excel",
    "microsoft excel": "Excel",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "tableau": "Tableau",
    "looker": "Looker",
    "jira": "Jira",
    "confluence": "Confluence",
    "sharepoint": "SharePoint",
    "salesforce": "Salesforce",
    # Methodologies
    "agile": "Agile",
    "scrum": "Agile",
    "kanban": "Kanban",
    # Misc tooling
    "git": "Git",
    "github": "GitHub",
    "gitlab": "GitLab",
    "postman": "Postman",
    "swagger": "Swagger",
    "openapi": "OpenAPI",
    "linux": "Linux",
    "unix": "Unix",
    "windows": "Windows",
    "macos": "macOS",
    "ssh": "SSH",
    "nginx": "Nginx",
    "apache": "Apache HTTP Server",
    "iis": "IIS",
    "sap": "SAP",
    "oracle": "Oracle",
    "servicenow": "ServiceNow",
    "workday": "Workday",
}


def _normalize_skill(skill: str) -> str:
    """Return the canonical form of a skill, or the stripped original."""
    key = skill.strip().lower()
    if not key:
        return ""
    return _SKILL_ALIASES.get(key, skill.strip())


def _dedupe_skills_within_posting(raw_skills: list[str]) -> list[str]:
    """Normalize and deduplicate skills for a single posting (at most once each)."""
    seen: set[str] = set()
    result: list[str] = []
    for skill in raw_skills:
        normalized = _normalize_skill(skill)
        if not normalized:
            continue
        key = normalized.lower()
        if key not in seen:
            seen.add(key)
            result.append(normalized)
    return result


# ---------------------------------------------------------------------------
# Percentile helper (deterministic, no external statistics dependency)
# ---------------------------------------------------------------------------

def _percentile(sorted_values: list[float], percentile: float) -> float:
    """Compute a percentile using linear interpolation between closest ranks.

    Deterministic across platforms; returns 0.0 for empty input.
    """
    if not sorted_values:
        return 0.0
    n = len(sorted_values)
    if n == 1:
        return sorted_values[0]
    rank = (percentile / 100.0) * (n - 1)
    lower = int(rank)
    upper = min(lower + 1, n - 1)
    frac = rank - lower
    return sorted_values[lower] + frac * (sorted_values[upper] - sorted_values[lower])


# ---------------------------------------------------------------------------
# Recency bucketing
# ---------------------------------------------------------------------------

def _bucket_recency(created_at: datetime | None, now: datetime) -> str:
    """Bucket a posting's age into a recency category."""
    if created_at is None:
        return "undated"
    age = now - created_at
    if age <= timedelta(days=7):
        return "0-7 days"
    if age <= timedelta(days=30):
        return "8-30 days"
    if age <= timedelta(days=60):
        return "31-60 days"
    return "61+ days"


# ---------------------------------------------------------------------------
# Salary representative value
# ---------------------------------------------------------------------------

def _representative_salary(posting: JobPosting) -> float | None:
    """Pick one representative numeric value per posting for band statistics.

    Prefers the upper bound (salary_max); falls back to salary_min. Returns
    None when no numeric salary is present.
    """
    if posting.salary_max is not None:
        return posting.salary_max
    if posting.salary_min is not None:
        return posting.salary_min
    return None


# ---------------------------------------------------------------------------
# Source coverage summary
# ---------------------------------------------------------------------------

def _summarize_source_coverage(
    source_metadata: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Aggregate provider metadata into a per-provider coverage summary."""
    coverage: dict[str, dict[str, Any]] = {}
    for src in source_metadata or []:
        name = str(src.get("provider", "unknown"))
        entry = coverage.setdefault(
            name,
            {"records_retrieved": 0, "coverage_limited": False, "errors": []},
        )
        entry["records_retrieved"] += int(src.get("records_retrieved", 0) or 0)
        if bool(src.get("coverage_limited")):
            entry["coverage_limited"] = True
        for err in src.get("errors") or []:
            entry["errors"].append(str(err))
    return coverage


# ---------------------------------------------------------------------------
# Main analytics computation
# ---------------------------------------------------------------------------

def compute_market_analytics(
    postings: list[JobPosting],
    source_metadata: list[dict[str, Any]],
    request: Any,
    plan: Any,
    *,
    llm_skills: dict[str, list[str]] | None = None,
    now: datetime | None = None,
) -> MarketAnalytics:
    """Compute deterministic market analytics across deduplicated postings.

    Parameters
    ----------
    postings:
        Deduplicated job postings (the analysis input).
    source_metadata:
        Provider metadata records from the search (used for source coverage).
    request:
        The original hiring request (used for market-representativeness notes).
    plan:
        The search plan (used for target market context).
    llm_skills:
        Optional mapping of posting_id -> LLM-extracted skills. When provided,
        these are merged with each posting's native skills before frequency
        calculation.
    now:
        Reference time for recency bucketing (defaults to now; injected for
        deterministic tests).
    """
    reference_now = now or DEFAULT_NOW
    total = len(postings)

    # --- Merge LLM-extracted skills into posting skill sets ----------------
    postings_for_skills = list(postings)
    if llm_skills:
        merged: list[JobPosting] = []
        for posting in postings:
            native = list(posting.skills)
            extra = [s for s in (llm_skills.get(posting.posting_id) or []) if s]
            combined = _dedupe_skills_within_posting(native + extra)
            if combined != native:
                merged.append(posting.model_copy(update={"skills": combined}))
            else:
                merged.append(posting)
        postings_for_skills = merged

    # --- Recency ----------------------------------------------------------
    recency_counter: Counter[str] = Counter()
    undated_count = 0
    for posting in postings:
        bucket = _bucket_recency(posting.created_at, reference_now)
        recency_counter[bucket] += 1
        if bucket == "undated":
            undated_count += 1
    recency_counts = dict(sorted(recency_counter.items()))

    # --- Top employers ----------------------------------------------------
    employer_counter: Counter[str] = Counter()
    employer_ids: dict[str, list[str]] = defaultdict(list)
    for posting in postings:
        if posting.company:
            employer_counter[posting.company] += 1
            employer_ids[posting.company].append(posting.posting_id)
    top_employers = [
        EmployerCount(
            company=company,
            posting_count=count,
            posting_ids=sorted(employer_ids[company]),
        )
        for company, count in employer_counter.most_common()
    ]

    # --- Compensation -----------------------------------------------------
    compensation = _compute_compensation(postings)

    # --- Top skills -------------------------------------------------------
    skill_groups: dict[str, dict[str, Any]] = {}
    for posting in postings_for_skills:
        posting_skills = _dedupe_skills_within_posting(posting.skills)
        for skill in posting_skills:
            key = skill.lower()
            group = skill_groups.setdefault(
                key,
                {"canonical": skill, "variants": set(), "posting_ids": set(), "posting_count": 0},
            )
            group["posting_ids"].add(posting.posting_id)
            group["posting_count"] += 1
            for raw in posting.skills:
                if _normalize_skill(raw).lower() == key:
                    group["variants"].add(raw)

    total_for_share = total if total else 1
    top_skills = [
        SkillCount(
            skill=group["canonical"],
            posting_count=group["posting_count"],
            share_of_postings=round(group["posting_count"] / total_for_share, 4),
            variants_merged=sorted(group["variants"] - {group["canonical"]}),
            posting_ids=sorted(group["posting_ids"]),
        )
        for group in sorted(
            skill_groups.values(), key=lambda g: (-g["posting_count"], g["canonical"])
        )
    ]

    # --- Location distribution --------------------------------------------
    location_counter: Counter[str] = Counter()
    location_ids: dict[str, list[str]] = defaultdict(list)
    missing_location = 0
    for posting in postings:
        loc = posting.location or "(unspecified)"
        location_counter[loc] += 1
        location_ids[loc].append(posting.posting_id)
        if not posting.location:
            missing_location += 1

    # --- Sample limitations -----------------------------------------------
    limitations: list[str] = []

    coverage = _summarize_source_coverage(source_metadata)
    coverage_limited = any(v["coverage_limited"] for v in coverage.values())
    providers_used = ", ".join(sorted(coverage)) or "none"
    if coverage_limited:
        limitations.append(
            "Source coverage limitation: one or more providers do not cover the "
            f"requested market (providers used: {providers_used})."
        )

    if total == 0:
        limitations.append(
            "No postings were retrieved for the requested market; no comparative "
            "analytics can be computed."
        )
    else:
        disclosed_share = compensation.disclosed_share
        if disclosed_share == 0 and compensation.total_postings:
            limitations.append(
                "No employer-disclosed salaries with known currency and period; "
                "compensation insights are limited."
            )
        elif disclosed_share < 0.3:
            limitations.append(
                f"Salary disclosure rate is low ({disclosed_share:.0%}); "
                "compensation bands are based on few disclosed postings."
            )
        if undated_count and undated_count == total:
            limitations.append("No posting dates available; recency cannot be assessed.")
        elif undated_count and undated_count > total / 2:
            limitations.append(
                f"{undated_count} of {total} postings lack a date; recency is partial."
            )
        if missing_location and missing_location == total:
            limitations.append("No location data available for any posting.")
        elif missing_location:
            limitations.append(
                f"{missing_location} of {total} postings lack a location; "
                "location distribution is partial."
            )

    # Add location distribution as a descriptive limitation note for transparency.
    if location_counter:
        top_locations = ", ".join(
            f"{loc} ({count})" for loc, count in location_counter.most_common(5)
        )
        limitations.append(f"Location distribution: {top_locations}.")

    # Add source coverage note.
    if coverage:
        coverage_note = "; ".join(
            f"{name}: {info['records_retrieved']} record(s)"
            + (" [coverage limited]" if info["coverage_limited"] else "")
            for name, info in sorted(coverage.items())
        )
        limitations.append(f"Source coverage: {coverage_note}.")

    return MarketAnalytics(
        total_postings=total,
        recency_counts=recency_counts,
        top_employers=top_employers,
        compensation=compensation,
        top_skills=top_skills,
        sample_limitations=limitations,
    )


def _compute_compensation(postings: list[JobPosting]) -> CompensationSummary:
    """Compute compensation statistics separating disclosed, predicted, and missing salaries."""
    total = len(postings)
    disclosed_comparable_count = 0
    disclosed_unknown_period_count = 0
    predicted_count = 0
    missing_salary_count = 0
    unspecified_with_salary_count = 0

    disclosed_bands: dict[tuple[str, str], list[float]] = defaultdict(list)
    disclosed_band_ids: dict[tuple[str, str], list[str]] = defaultdict(list)
    predicted_bands: dict[tuple[str, str], list[float]] = defaultdict(list)
    predicted_band_ids: dict[tuple[str, str], list[str]] = defaultdict(list)

    notes: list[str] = []

    for posting in postings:
        if not posting.has_salary:
            missing_salary_count += 1
            continue

        value = _representative_salary(posting)
        if value is None:
            missing_salary_count += 1
            continue

        if posting.salary_is_predicted is False:
            if posting.salary_currency and posting.salary_period != "unknown":
                disclosed_comparable_count += 1
                key: tuple[str, str] = (posting.salary_currency, posting.salary_period)
                disclosed_bands[key].append(value)
                disclosed_band_ids[key].append(posting.posting_id)
            else:
                disclosed_unknown_period_count += 1
        elif posting.salary_is_predicted is True:
            predicted_count += 1
            if posting.salary_currency and posting.salary_period != "unknown":
                currency = posting.salary_currency or "UNK"
                period = posting.salary_period
                key = (currency, period)
                predicted_bands[key].append(value)
                predicted_band_ids[key].append(posting.posting_id)
        else:
            # salary_is_predicted is None: numeric salary present but kind undisclosed.
            unspecified_with_salary_count += 1
            disclosed_unknown_period_count += 1

    if unspecified_with_salary_count:
        notes.append(
            f"{unspecified_with_salary_count} posting(s) carry numeric salary figures "
            "with undisclosed kind (neither confirmed employer-disclosed nor "
            "API-predicted). They are treated as unverified disclosed salaries."
        )

    disclosed_share = (
        disclosed_comparable_count / total if total else 0.0
    )

    disclosed_band_stats = _build_band_stats(
        disclosed_bands, disclosed_band_ids, "disclosed"
    )
    predicted_band_stats = _build_band_stats(
        predicted_bands, predicted_band_ids, "predicted"
    )

    if disclosed_band_stats and predicted_band_stats:
        notes.append(
            "Employer-disclosed and API-predicted salaries are reported in separate "
            "bands; do not compare them directly."
        )

    return CompensationSummary(
        total_postings=total,
        disclosed_comparable_count=disclosed_comparable_count,
        disclosed_unknown_period_count=disclosed_unknown_period_count,
        predicted_count=predicted_count,
        missing_salary_count=missing_salary_count,
        disclosed_share=round(disclosed_share, 4),
        disclosed_bands=disclosed_band_stats,
        predicted_bands=predicted_band_stats,
        notes=notes,
    )


def _build_band_stats(
    bands: dict[tuple[str, str], list[float]],
    band_ids: dict[tuple[str, str], list[str]],
    salary_kind: SalaryKind,
) -> list[SalaryBandStats]:
    """Build sorted SalaryBandStats from grouped salary values."""
    stats: list[SalaryBandStats] = []
    for (currency, period), values in bands.items():
        sorted_values = sorted(values)
        ids = sorted(band_ids[(currency, period)])
        stats.append(
            SalaryBandStats(
                currency=currency,
                period=period,
                salary_kind=salary_kind,
                posting_count=len(sorted_values),
                posting_ids=ids,
                min_value=sorted_values[0],
                p25_value=_percentile(sorted_values, 25),
                median_value=_percentile(sorted_values, 50),
                p75_value=_percentile(sorted_values, 75),
                max_value=sorted_values[-1],
            )
        )
    stats.sort(key=lambda b: (-b.posting_count, b.currency, b.period))
    return stats
