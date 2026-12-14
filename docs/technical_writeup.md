# Technical Write-up — Talent Market Scout Agent

## Problem and Solution

**Problem:** Hiring teams need data-driven market intelligence (demand, compensation, skills, hiring difficulty) for a specific role and location, but job boards provide only raw listings without synthesis.

**Solution:** A LangGraph agent that fetches live job postings, runs deterministic analytics and LLM-powered skill extraction, assigns confidence and hiring-outlook ratings, and emits a client-ready JSON/Markdown brief — with a real human-in-the-loop clarification step for ambiguous requests.

## Architecture

The agent is a LangGraph `StateGraph` with a typed `AgentState`. Nodes: `intake_clarity` → (optional `clarify` via `interrupt()`) → `plan_search` → `fetch_agent` → `ToolNode(search_jobs)` → `process_results` → (optional `broaden_search`) → `analyze_market` → `generate_brief` → `END`.

- **Gemini** (`ThoughtSignatureChatGoogleGenerativeAI`) handles clarity assessment, job-search tool calling, and skill extraction. Thought signatures are preserved across tool round-trips.
- **Youth4work Jobs API** (India-only) supplies real postings via a LangChain `@tool` wrapped in `ToolNode`.
- **Per-run outputs** are written to `output/runs/<run_id>/` (transcript, postings, analytics, brief.json, brief.md, run_metadata.json) so runs never collide.

## Human-in-the-Loop Design

The `clarify` node calls `interrupt()`, surfacing ambiguities and questions to the client. The graph halts, preserving state via `MemorySaver` checkpointing on a `thread_id`. The client collects terminal answers and resumes with `Command(resume=answers)`. The graph re-enters `clarify`, now with `clarification_answers`, and proceeds with the refined role/location. Clarified values remain authoritative across retries.

## Data Acquisition and Normalization

`search_jobs` → `ProviderRegistry` → `Youth4workProvider`. The registry enforces provider country coverage (Youth4work = IN only) **before** calling the API, so no Indian postings are ever returned for a US query. Postings are normalized into `JobPosting` Pydantic models, deduplicated (by provider ID + conservative fingerprint), and geographically filtered. Salary fields are populated only when explicitly present — never inferred.

## Analysis and Confidence Methodology

**Analytics** (pure Python): posting counts, employers, recency buckets, location distribution, compensation bands grouped by `(currency, period, salary_kind)`, skill frequency counted once per posting with safe alias normalization (e.g., `js`→`JavaScript`). Unknown-period salaries are excluded from period-specific bands; disclosed and predicted salaries stay separate.

**Confidence** (High/Medium/Low): weighted by posting count, source coverage, recency/completeness, salary disclosure, and market representativeness. Two-posting samples are never High. Every rating carries a reason.

**Outlook** (exactly one of Favourable/Competitive/Hard to fill): zero postings or low confidence → `Hard to fill` with a "provisional" reason.

## Error Handling and Limitations

- Provider failures are caught and recorded as errors; the graph continues to reporting.
- Coverage limitations block unsupported markets pre-fetch; zero-posting runs still produce an honest brief.
- Missing salary/date/location fields are excluded, not fabricated.
- Youth4work is India-only; US/other markets return zero postings with explicit coverage disclosure.

## Key Design Decisions

- **Per-run directories** (`output/runs/<run_id>/`) prevent output collisions across runs.
- **No data fabrication** — every statistic traces back to retrieved postings.
- **CLI-only** (Typer) — no FastAPI/Streamlit in this release.
- **Real `interrupt()`/`Command(resume=...)`** — no simulated pauses.

## Future Improvements

- Add Adzuna provider for US/UK coverage.
- Add FastAPI/Streamlit UI.
- Persistent checkpointer (SQLite) for multi-session durability.
- Salary currency conversion for cross-market comparison.
