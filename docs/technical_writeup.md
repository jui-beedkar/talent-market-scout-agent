# Technical Write-up — Talent Market Scout Agent

## Problem and Solution

**Problem:** Hiring teams need data-driven market intelligence (demand, compensation, skills, hiring difficulty) for a specific role and location, but job boards provide only raw listings without synthesis.

**Solution:** A human-in-the-loop LangGraph agent that fetches live job postings, runs deterministic analytics and LLM-powered skill extraction, assigns confidence and hiring-outlook ratings, and emits a client-ready JSON/Markdown brief — with a real human-in-the-loop clarification step for ambiguous requests.

The stack is Python 3.11+, LangGraph (`StateGraph` with a typed `AgentState`), LangChain (`@tool` + `ToolNode`), Google Gemini, and Pydantic v2.

## Architecture

The agent is a LangGraph `StateGraph` with a typed `AgentState`. Node chain:

```
intake_clarity → clarify (interrupt) → plan_search → fetch_agent ⇄ tools (ToolNode)
              → process_results → broaden_search → analyze_market → generate_brief → END
```

- **Intake and clarity assessment:** understand the requested role, location, seniority, and hiring preferences; decide whether clarification is needed.
- **Human clarification:** pause the graph with LangGraph `interrupt()` when the request is ambiguous.
- **Search planning and retrieval:** build a `SearchPlan` and retrieve real job postings through a LangChain `@tool` (`search_jobs`) executed by `ToolNode`.
- **Provider integration:** Adzuna and Youth4work sit behind a `ProviderRegistry`. Every eligible provider that covers the resolved market is queried (deterministic fan-out), with independent error handling and cross-provider deduplication.
- **Analysis and reporting:** compute demand, compensation, employer distribution, recency, and skill frequency. Gemini assists with skill extraction, while deterministic Python analytics compute market statistics.
- **Final output:** a structured Pydantic JSON brief plus a Markdown brief containing market insights, confidence levels, a recommendation, and a hiring outlook.

**Gemini** runs through `ThoughtSignatureChatGoogleGenerativeAI` (default model `gemini-3.5-flash-lite`) and handles clarity assessment, job-search tool calling, and skill extraction. Thought signatures are preserved across tool round-trips.

### Interfaces

The same compiled graph and checkpointer back four entry points:

- **FastAPI backend** (`app/api/`) — the JSON API consumed by the web frontend.
- **React + Vite frontend** (`frontend/`) — Overview, New Analysis, Market Report, Job Evidence, History, and About pages.
- **Streamlit UI** (`app/ui/`, launched via `run_ui.ps1`) — a server-rendered alternative interface.
- **Typer CLI** (`app/cli.py`).

**API surface:** `POST /api/analyses`, `POST /api/analyses/{run_id}/resume`, `GET /api/analyses`, `GET /api/analyses/{run_id}`, `GET /api/analyses/{run_id}/report`, `GET /api/analyses/{run_id}/postings`, `GET /api/analyses/{run_id}/analytics`, `GET /api/dashboard/metrics`, and `GET /health`.

### Per-run outputs

Each run writes to `output/runs/<run_id>/`: `transcript.json`, `postings.json`, `analytics.json`, `brief.json`, `brief.md`, and `run_metadata.json`, so runs never collide.

## Human-in-the-Loop Design

The `clarify` node calls LangGraph's real `interrupt()` (no simulated pauses), surfacing ambiguities and 1–3 targeted questions to the client. The graph halts and its state is checkpointed via `MemorySaver` on a `thread_id`. After the user responds, the client resumes the **same** execution with `Command(resume=answers)`. The clarified role and location remain authoritative during subsequent search attempts and retries.

Clear requests skip the clarification node entirely and proceed straight to search planning.

## Failure Modes and Handling

- **Ambiguous requests:** ask clarification questions before searching.
- **Unsupported / unresolved country coverage:** skip providers that do not cover the requested market, and disclose a **coverage limitation** rather than presenting missing data as zero market demand. An unresolved market (e.g. `"Remote"` or an unrecognized location) is never silently assumed to be US — it is reported as a coverage limitation instead of triggering an unrestricted search.
- **Provider/API failures:** handled independently per provider, so one unavailable source does not prevent other eligible sources from returning results.
- **Duplicate postings:** deduplicated by `(source, provider_job_id)` plus a conservative cross-provider fingerprint, while retaining full source attribution.
- **Insufficient postings:** bounded search broadening and retries (broaden retries capped at 2; the default `min_postings` threshold is 15).
- **Missing salary information:** salary, currency, and pay period are never inferred. Only disclosed, currency-known, period-known values are treated as comparable compensation; unknown-period and predicted values are reported separately.
- **Low evidence volume:** confidence levels (High / Medium / Low) with explicit reasons; two-posting samples are never rated High. Limitations are communicated in the final brief.

## Data Acquisition, Coverage and Normalization

`search_jobs` → `ProviderRegistry` → provider adapters. The registry enforces country coverage **before** calling any API.

- **Youth4work** — India only (`in`).
- **Adzuna** — 19 international markets: `at, au, be, br, ca, ch, de, es, fr, gb, in, it, mx, nl, nz, pl, sg, us, za`.

India queries **both** providers; other supported markets query **Adzuna only**. Provider fan-out is deterministic and cannot be narrowed by the LLM through tool arguments.

Postings are normalized into `JobPosting` Pydantic models, deduplicated, and geographically filtered against the resolved market. Salary fields are populated only when explicitly present. Configured secrets (Gemini key, Adzuna app id/key) are redacted from all log output.

## Analysis and Confidence Methodology

**Analytics** (pure Python): posting counts, employers, recency buckets, location distribution, compensation bands grouped by `(currency, period, salary_kind)`, and skill frequency counted once per posting with conservative alias normalization (e.g. `js` → `JavaScript`). Unknown-period salaries are excluded from period-specific bands; disclosed and predicted salaries stay separate.

**Confidence** (High / Medium / Low): weighted by posting count, source coverage, recency/completeness, salary disclosure, and market representativeness. Every rating carries a reason.

**Outlook** (exactly one of Favourable / Competitive / Hard to fill): zero postings or low confidence → `Hard to fill` with a provisional reason.

The final `MarketBrief` contains the role, location, summary, a list of evidence-backed insights, a single hiring recommendation (`suggested_title`, `salary_band_guidance`, `lead_skills`), a hiring outlook, run notes, and a generation timestamp.

## Key Design Decisions

- **Per-run directories** (`output/runs/<run_id>/`) prevent output collisions across runs.
- **No data fabrication** — every statistic traces back to retrieved postings.
- **Real `interrupt()` / `Command(resume=...)`** — no simulated pauses.
- **Deterministic provider fan-out** — the LLM cannot restrict which providers are queried.
- **Honest coverage reporting** — unsupported or unresolved markets are disclosed, never backfilled with assumed data.

Implementation note: a `finalize` node is registered in the graph but currently has no inbound edge (unreachable); it is retained but unused.

## What's Next

- **Persistent checkpoint storage:** `langgraph-checkpoint-sqlite` and `aiosqlite` are already declared in `pyproject.toml`, but every entry point still uses in-memory `MemorySaver`. Wire up the SQLite checkpointer so sessions survive backend restarts.
- Expand job-provider coverage and improve market representation across countries.
- Improve salary normalization and currency conversion for cross-market comparison.
- Add richer historical market trends and monitoring.
- Improve deployment reliability and production observability.
