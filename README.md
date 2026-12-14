# Talent Market Scout Agent

**A human-in-the-loop talent market research agent built with LangGraph, LangChain, Google Gemini, FastAPI, and the Youth4work Jobs API.**

Talent Market Scout turns a plain-language hiring request (role + location) into an
evidence-backed market brief: how many employers are hiring, which skills are in demand,
what salary bands look like, and how hard the role is likely to fill.

It is deliberately honest about data quality. It never fabricates postings, salaries, or
statistics; when a market is not covered by the configured provider it says so explicitly
instead of guessing.

> **Assessment context.** This project is the primary deliverable for the *Joveo AI
> Enablement Engineer Fellowship* assessment. Everything documented here is implemented in
> the repository and can be inspected and executed by a reviewer.

---

## 1. Project Overview

### Problem it solves
Hiring managers, recruiters, and talent-intelligence teams need fast, defensible answers to
questions such as:

- How many employers are actively hiring for this role in this city?
- Which skills appear most often in real postings?
- What salary bands should we budget for?
- Is this market favourable, competitive, or hard to fill?

Job boards return raw listings but no synthesis. This agent bridges that gap: it retrieves
live postings, computes deterministic analytics, extracts skills with an LLM, and produces a
client-ready report.

### Why an AI-powered agent
- **Ambiguity is the norm.** Requests like *"Engineer in Texas"* are under-specified. The
  agent assesses clarity and pauses for a human to refine the request (human-in-the-loop),
  rather than silently searching the wrong thing.
- **Tool use is required.** The agent must decide *when* to call a jobs API, how to react to
  thin results, and when to stop — a natural fit for a stateful, tool-calling graph.
- **Reasoning + determinism.** The LLM is used for language tasks (clarity, skill extraction)
  while all counts, salary bands, and outlook thresholds are computed deterministically, so
  numbers are reproducible and auditable.

### Main capabilities
1. Natural-language hiring-request intake.
2. LLM clarity assessment (clear vs. ambiguous) with clarifying questions.
3. Real human-in-the-loop pause/resume using LangGraph `interrupt()` + `Command(resume=...)`.
4. Real jobs API integration (Youth4work, India-focused) via a LangChain `@tool` and `ToolNode`.
5. Search planning, geographic relevance filtering, conservative deduplication, and
   search-broadening retries when results are too thin.
6. Deterministic market analytics: demand, employers, recency, compensation (by currency and
   pay period), and skill frequency.
7. Confidence levels and a hiring outlook.
8. Structured JSON reports plus human-readable Markdown briefs.
9. A React + TypeScript frontend and a FastAPI backend over the same graph.
10. Run history and per-run saved artifacts.

### Technology stack (summary)
Python 3.11+, LangGraph, LangChain, `langchain-google-genai` (Gemini), Pydantic v2,
FastAPI + uvicorn, httpx + tenacity, Typer; React 19 + TypeScript + Vite + Tailwind CSS v4 +
shadcn/ui + Recharts; pytest + respx + ruff. Full details in
[Section 5](#5-technology-stack).

---

## 2. Key Features

Each item below is implemented in the codebase. Where something is partial or unverified it
is labelled as such.

### Natural-language hiring request intake
A `HiringRequest` (Pydantic) captures role, location, optional seniority, work mode, preferred
currency, and target postings. It is provided by the CLI, the React form, or the API —
see [`app/schemas.py`](app/schemas.py) and [`app/api/__init__.py`](app/api/__init__.py).

### Request clarity assessment
The `intake_clarity` node asks Gemini for a structured `ClarityAssessment` (clear/ambiguous,
reasoning, ambiguities, and 1–3 clarifying questions when unclear). If the LLM is unavailable,
it fails **safe** to `is_clear=True` so the workflow can still proceed. See
[`app/graph/nodes.py`](app/graph/nodes.py).

### Human-in-the-loop clarification
When the request is ambiguous, the `clarify` node calls LangGraph `interrupt()`, returning the
agent's actual questions. The run halts and a checkpoint is stored. Answers resume the **same**
thread via `Command(resume=answers)`, and the clarified role/location then drive the search.

### LangGraph workflow orchestration
A compiled `StateGraph` with explicit nodes and conditional edges (see
[Section 4](#4-langgraph-workflow)). The graph is shared by the CLI, the Streamlit UI, and the
FastAPI backend — business logic is not duplicated.

### Real jobs API integration
`search_jobs` is a LangChain `@tool` that delegates to a provider-agnostic registry and the
`Youth4workProvider`, which performs real HTTP calls to the public Youth4work MCP endpoint.
Postings are normalized into `JobPosting` records.

### Search planning, broadening and retries
`plan_search` builds a `SearchPlan` (refined role, location query, inferred country code,
target postings). After retrieval, `route_after_results` decides whether to analyze or to
broaden:
- enough postings → analyze;
- zero postings **and** every provider reported a coverage limitation → analyze (produce an
  honest zero-result report);
- otherwise, if retries remain → `broaden_search` (max **2** retries by default);
- else → analyze.

`broaden_search` never discards the requested location/country — it only generalizes the role
keywords, and a fresh `search_jobs` tool call is issued through the agent.
*Verification note:* the number of actual retries depends on the LLM re-calling the tool; this
is covered by deterministic tests with a fake model, but a live multi-retry run has not been
observed.

### Job normalization and deduplication
Two-layer, conservative deduplication in [`app/providers/base.py`](app/providers/base.py):
1. exact `(provider, provider_job_id)`;
2. a cross-provider fingerprint `(normalized title, normalized company, normalized location)`
   that requires **both** title and company to be non-empty.
Duplicates are merged (provenance, skills, and strictly-missing non-salary fields are combined,
never overwritten with guesses). Postings that clearly belong to a different country than the
requested market are filtered out.

### Market demand analysis
Deterministic counts in [`app/analysis/analytics.py`](app/analysis/analytics.py): total
postings, distinct employers, employer frequency, and recency buckets
(0–7 / 8–30 / 31–60 / 61+ / undated).

### Salary analysis with currency and pay-period safeguards
Compensation is **never** mixed across currencies or pay periods. Each band is computed for a
single `(currency, period, salary_kind)` tuple. Employer-disclosed and API-predicted salaries
are kept in separate bands, and unknown-period salaries are excluded from period-specific
statistics. Q1/median/Q3 use linear interpolation.

### Skill extraction and normalization
`extract_skills_with_llm` (Gemini structured output, batched ≤200 postings) extracts skills
from descriptions and merges them with provider-native skills. A safe alias map normalizes
common equivalents (e.g. `js` → `JavaScript`). Each skill is counted **at most once per
posting** before frequency aggregation.

### Confidence levels and hiring outlook
`assess_confidence` returns High / Medium / Low with a reason (weighted by sample size,
coverage, recency, and salary disclosure; a two-posting sample is never High).
`assess_outlook` returns exactly one of *Favourable*, *Competitive*, or *Hard to fill*;
zero-postings or Low confidence yields *Hard to fill* with a provisional reason.

### Structured JSON and readable Markdown reports
`generate_brief` assembles a validated Pydantic `MarketBrief`, written as `brief.json` and
`brief.md` alongside the raw transcript, postings, and analytics.

### React frontend and FastAPI backend
A React 19 + TypeScript frontend (`frontend/`) talks to a FastAPI backend
([`app/api/__init__.py`](app/api/__init__.py)) that owns a single long-lived compiled graph
with a checkpointer, so `interrupt()`/resume works across HTTP requests.

### Run history and saved output artifacts
Every run writes to a unique `output/runs/<run_id>/` directory, and the dashboard metrics are
computed strictly from those saved artifacts.

---

## 3. System Architecture

```mermaid
flowchart LR
    subgraph Client
        CLI["CLI (Typer)"]
        REACT["React + Vite frontend"]
        ST["Streamlit UI (optional / legacy)"]
    end

    subgraph Backend
        API["FastAPI app<br/>app/api:app"]
        GRAPH["Compiled LangGraph StateGraph<br/>+ checkpointer (thread state)"]
    end

    subgraph Agent
        GEM["Gemini LLM<br/>clarity, tool-calling, skills"]
        TOOL["search_jobs @tool -> ToolNode"]
    end

    subgraph External
        Y4W["Youth4work Jobs API<br/>(India-focused)"]
    end

    subgraph Storage
        OUT["output/runs/&lt;run_id&gt;/<br/>transcript, postings, analytics, brief"]
    end

    CLI --> GRAPH
    REACT -->|HTTP /api| API
    ST --> GRAPH
    API --> GRAPH
    GRAPH <--> GEM
    GRAPH --> TOOL
    TOOL -->|httpx| Y4W
    GRAPH --> OUT
    API --> OUT
```

### Component responsibilities
| Component | Location | Responsibility |
|-----------|----------|----------------|
| CLI | `app/cli.py` | Interactive runs, clarification prompts, run listing |
| FastAPI backend | `app/api/__init__.py` | HTTP surface, background execution, run registry, artifact serving |
| React frontend | `frontend/` | Request form, live progress, clarification UI, report/evidence/history pages |
| Streamlit UI | `app/ui/` | Optional/legacy dashboard over the same graph |
| Graph | `app/graph/` | State, nodes, routing, compilation, Gemini compatibility |
| Providers | `app/providers/` | Provider abstraction, registry, Youth4work adapter, dedup, geo filtering |
| Tool | `app/tools/jobs.py` | LangChain `search_jobs` tool |
| Analysis | `app/analysis/` | Analytics, skill extraction, confidence, outlook, report, artifact writer |
| Schemas | `app/schemas.py` | All Pydantic contracts |
| Config | `app/config.py` | Env-driven settings + secret handling |

### Data flow
1. A client submits a hiring request (CLI args, HTTP POST, or Streamlit form).
2. The graph assesses clarity; if ambiguous it pauses via `interrupt()` and waits.
3. On resume, `plan_search` produces a `SearchPlan`.
4. `fetch_agent` prompts Gemini with the `search_jobs` tool bound; when the model requests a
   tool call, `ToolNode` executes it and the `ToolMessage` returns to `fetch_agent`.
5. `process_results` parses tool output, normalizes, filters by geography, deduplicates, and
   records source metadata.
6. If results are insufficient, `broaden_search` generalizes the role and re-enters
   `fetch_agent` (bounded retries).
7. `analyze_market` computes deterministic analytics, LLM skills, confidence, and outlook.
8. `generate_brief` assembles the `MarketBrief` and writes per-run artifacts.

---

## 4. LangGraph Workflow

### Graph state
[`app/graph/state.py`](app/graph/state.py) defines `AgentState` (a `TypedDict`). The only
required input key is `hiring_request`; everything else is populated as the run progresses.
`messages` is declared as `Annotated[list[AnyMessage], add_messages]` so LangGraph registers
the append reducer rather than overwriting history.

### Nodes
| Node | Purpose |
|------|---------|
| `intake_clarity` | Assesses clarity via Gemini structured output; generates `run_id` |
| `clarify` | Pauses via `interrupt()` and returns the agent's questions |
| `plan_search` | Builds the `SearchPlan` (applies clarification answers) |
| `fetch_agent` | Calls Gemini with `search_jobs` bound; decides to call tools or conclude |
| `tools` | `ToolNode` that executes `search_jobs` |
| `process_results` | Parses ToolMessages, geo-filters, deduplicates, records metadata |
| `broaden_search` | Broadens role keywords (keeps location/country) and retries |
| `analyze_market` | Deterministic analytics + LLM skills + confidence + outlook |
| `generate_brief` | Assembles `MarketBrief` and writes per-run artifacts |

> **Note (known dead code):** a `finalize` node is registered and wired `finalize → END`, but
> there is **no edge into it**, so it is currently unreachable. It does not affect behaviour.
> See [`app/graph/workflow.py`](app/graph/workflow.py).

### Conditional transitions
- `route_after_clarity`: → `clarify` if ambiguous, else → `plan_search`.
- `route_after_fetch_agent`: → `tools` if Gemini requested tool calls, else → `process_results`.
- `route_after_results`: → `analyze_market` if enough postings (or an all-providers
  coverage-limited zero-result); → `broaden_search` while retries remain; else → `analyze_market`.

### Workflow diagram (matches the compiled graph)
```mermaid
flowchart TD
    START([START]) --> intake_clarity[intake_clarity]
    intake_clarity -->|route_after_clarity| clarity{is_clear?}
    clarity -->|no| clarify["clarify<br/>interrupt() + Command(resume=...)"]
    clarity -->|yes| plan_search[plan_search]
    clarify --> plan_search
    plan_search --> fetch_agent["fetch_agent<br/>Gemini + bound tools"]
    fetch_agent -->|route_after_fetch_agent| need_tool{tool calls?}
    need_tool -->|yes| tools["tools: ToolNode(search_jobs)"]
    need_tool -->|no| process_results[process_results]
    tools --> fetch_agent
    process_results -->|route_after_results| enough{enough postings?}
    enough -->|insufficient and retries left| broaden_search[broaden_search]
    enough -->|sufficient / coverage-limited / out of retries| analyze_market[analyze_market]
    broaden_search --> fetch_agent
    analyze_market --> generate_brief[generate_brief]
    generate_brief --> END([END])

    finalize["finalize (registered, unreachable)"] --> END
```

### Interrupt, resume, threads and checkpointing
- The `clarify` node calls `interrupt({role, location, ambiguities, questions})`, which halts
  the graph and surfaces the payload to the caller (`__interrupt__` in the returned state).
- Resumption uses `Command(resume=answers)` with the **same** `thread_id`, so the original
  context is retained and the clarified role/location flow into `plan_search`.
- The checkpointer actually used is LangGraph's **`MemorySaver`** (in-memory), for both the CLI
  and the API. `thread_id` is the correlation key; the API exposes it to clients as `run_id`.
- **Limitation:** because `MemorySaver` is in-memory, an in-flight clarification cannot be
  resumed after the backend process restarts. A durable SQLite checkpointer is listed as an
  optional dependency but is **not** wired in.

### LLM and tool-calling flow
- Clarity and skill extraction use Gemini **structured output** (Pydantic models).
- The search step uses Gemini **tool calling** (`llm.bind_tools([search_jobs])`).
- Gemini thought signatures are preserved across tool round-trips by
  [`app/graph/gemini_compat.py`](app/graph/gemini_compat.py).
- `ToolNode` executes `search_jobs`; the resulting `ToolMessage` is appended to `messages` and
  returned to `fetch_agent`. A `max_tool_iterations` guard (default 3) prevents tool loops.

---

## 5. Technology Stack

| Technology | Role | Notes |
|------------|------|-------|
| Python | Runtime | `requires-python >= 3.11` |
| LangGraph | Agent orchestration | `>=0.3,<0.5`; `StateGraph`, `interrupt()`, `Command`, `ToolNode`, `MemorySaver` |
| LangChain | Tools & messages | `>=0.3,<0.4`; `@tool`, message types |
| Google Gemini | LLM | via `langchain-google-genai >=2.1,<3.0`; clarity, tool-calling, skill extraction |
| Pydantic v2 + pydantic-settings | Schemas & config | validated models and env-driven settings |
| FastAPI + uvicorn | HTTP backend | `api` optional dependency extra |
| httpx + tenacity | HTTP + retries | provider calls with exponential backoff |
| Typer | CLI | `talent-market-scout` console script |
| React 19 | Frontend | `frontend/` |
| TypeScript | Frontend types | `~7.0` |
| Vite | Frontend build/dev server | dev proxy `/api → http://localhost:8000` |
| Tailwind CSS v4 + shadcn/ui (Radix) | UI system | components in `frontend/src/components/ui` |
| Recharts | Charts | salary / employer / skill visualisations |
| react-hook-form + zod | Frontend forms | request form validation |
| pytest + respx | Testing | unit + HTTP-mocked provider tests |
| ruff | Python linting | `app/`, `tests/`, `scripts/` |
| oxlint | Frontend linting | `npm run lint` |

**Jobs API provider actually implemented:** Youth4work (`app/providers/youth4work.py`), covering
**India only**.

> **Honesty note on Adzuna:** `ADZUNA_*` settings exist in the configuration and `.env.example`,
> but **no Adzuna provider adapter is implemented or registered**. The registry only registers
> `Youth4workProvider`. Automated tests use `respx` to mock HTTP; there is no live Adzuna call.

**Optional / legacy:** Streamlit (`app/ui/`) is preserved but is **not** a declared dependency
(install separately with `pip install streamlit`). The React frontend is the recommended UI.

---

## 6. Project Structure

```text
RecruitAgent/
├── app/
│   ├── __init__.py
│   ├── config.py                 # Settings (pydantic-settings), secret handling, logging
│   ├── schemas.py                # All Pydantic contracts (HiringRequest, MarketBrief, ...)
│   ├── cli.py                     # Typer CLI (run, list-runs)
│   ├── graph/
│   │   ├── state.py               # AgentState TypedDict
│   │   ├── nodes.py               # Graph nodes + routing + clarification handling
│   │   ├── workflow.py            # build_graph(): compiles the StateGraph
│   │   └── gemini_compat.py       # Thought-signature-preserving Gemini wrapper
│   ├── providers/
│   │   ├── base.py                # JobProvider ABC, geo filtering, deduplication
│   │   ├── registry.py            # ProviderRegistry + get_default_registry()
│   │   └── youth4work.py          # Youth4work HTTP adapter (India-only)
│   ├── tools/
│   │   └── jobs.py                # LangChain @tool: search_jobs
│   ├── analysis/
│   │   ├── analytics.py           # Deterministic demand/salary/skill analytics
│   │   ├── skill_extraction.py    # LLM skill extraction (batched <=200)
│   │   ├── confidence.py          # High/Medium/Low + reason
│   │   ├── outlook.py             # Favourable/Competitive/Hard to fill
│   │   ├── report.py              # MarketBrief assembly + JSON/Markdown writers
│   │   └── output_writer.py       # Per-run artifact directories
│   ├── api/
│   │   └── __init__.py            # FastAPI app (app.api:app)
│   └── ui/                        # Optional Streamlit UI (preserved)
│       ├── main.py, service.py, components.py, styles.py
│       └── views/                 # overview, new_analysis, report, history, about
├── frontend/                      # React 19 + TS + Vite + Tailwind + shadcn/ui
│   ├── src/pages/                 # Overview, NewAnalysis, MarketReport, JobEvidence, History, About
│   ├── src/components/            # ui/, layout/, dashboard/
│   ├── src/lib/api.ts             # Typed API client
│   └── vite.config.ts             # Dev proxy /api -> :8000
├── tests/                         # 13 files, 104 tests
├── scripts/                       # Manual/live helper scripts (see below)
├── samples/                       # Two genuine saved sample runs
│   ├── clear_request/
│   └── ambiguous_request/
├── docs/
│   ├── technical_writeup.md
│   └── demo_script.md
├── output/                        # Created at runtime
│   ├── run_index.json             # API run registry (thread -> run metadata)
│   └── runs/<run_id>/             # Per-run artifacts (created on first run)
├── run_ui.ps1                     # Streamlit launcher
├── pyproject.toml                 # Packaging, dependencies, pytest/ruff config
├── .env.example                   # Placeholders only
└── README.md
```

### Purpose of important directories
- **`app/graph/`** — the agent itself: state schema, nodes, routing, compilation.
- **`app/providers/`** — pluggable job sources, geographic filtering, deduplication.
- **`app/tools/`** — LangChain tool(s) the agent can call.
- **`app/analysis/`** — deterministic analytics and report/artifact generation.
- **`app/api/`** — FastAPI layer exposing the graph over HTTP.
- **`app/ui/`** — optional Streamlit dashboard (still used; preserved intentionally).
- **`frontend/`** — the recommended React UI.
- **`tests/`** — pytest suite (unit + API + graph workflow).
- **`scripts/`** — manual/live helpers:
  - `live_test_youth4work.py` — one controlled live Youth4work request;
  - `smoke_test_gemini.py` — verifies the configured Gemini model is usable;
  - `test_agent_flow.py` — live two-flow demonstration via Gemini + Youth4work;
  - `create_samples.py` — regenerates the `samples/` runs.
- **`samples/`** — genuine saved runs (`clear_request`, `ambiguous_request`) with full artifacts.
- **`docs/`** — technical write-up and demo script.
- **`output/`** — runtime artifacts: the API run index and per-run directories.

---

## 7. Prerequisites

| Requirement | Version | Needed for |
|-------------|---------|------------|
| Python | 3.11 or newer | backend, CLI, tests |
| pip | bundled with Python | installing dependencies |
| Git | any recent | cloning the repository |
| Node.js + npm | Node 18+ (developed on Node 24) | React frontend |
| Google Gemini API key | — | clarity assessment, tool-calling, skill extraction |
| Streamlit | any recent | **only** if you want the optional Streamlit UI |

**Credentials required by the running implementation:** only `GEMINI_API_KEY`. The active job
provider (Youth4work) is a public endpoint and needs no credentials. Adzuna credentials are
**not** required because no Adzuna adapter is implemented.

---

## 8. Installation and Setup

All commands are Windows PowerShell, run from the repository root unless stated otherwise.

```powershell
# 1. Clone the repository (replace the URL with the final public URL when known)
git clone https://github.com/<your-org>/<your-repo>.git
cd RecruitAgent

# 2. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# If PowerShell blocks activation, run once:
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

# 3. Install the project with the API extra (FastAPI + uvicorn) and dev tools
pip install -e ".[api,dev]"

# 4. Create your environment file from the template
copy .env.example .env
# Then open .env and set GEMINI_API_KEY (see Section 9)

# 5. (Frontend only) install Node dependencies
cd frontend
npm install
cd ..
```

Notes:
- `pip install -e ".[api]"` is required for the FastAPI backend; `.[dev]` adds pytest, respx,
  and ruff. Installing plain `pip install -e .` omits FastAPI and uvicorn.
- For the optional Streamlit UI, additionally run `pip install streamlit`.

### Configuring secrets safely
- `.env` is gitignored (see [`.gitignore`](.gitignore)); `.env.example` contains **placeholders
  only**.
- Never commit real keys. The application loads secrets as `SecretStr`, refuses placeholders,
  and masks configured secrets in logs and error messages via `Settings.redact_secrets()`.
- Only put secrets in your local `.env` (or your shell environment); nothing else in the repo
  should contain credentials.

---

## 9. Configuration

Settings are defined in [`app/config.py`](app/config.py) and loaded from `.env` or environment
variables. All variables are **optional except `GEMINI_API_KEY`** (required for LLM-backed
steps). Values shown are safe placeholders.

| Variable | Required | Format | Default | Purpose |
|----------|----------|--------|---------|---------|
| `GEMINI_API_KEY` | **Yes** | string | — | Gemini API key (`your_gemini_api_key_here`) |
| `GEMINI_MODEL` | No | model id | `gemini-3.5-flash-lite` | Model used for clarity, tool-calling, skills |
| `GEMINI_TEMPERATURE` | No | float `0.0–2.0` | `0.1` | Sampling temperature |
| `GEMINI_TIMEOUT_SECONDS` | No | float > 0 | `30` | Gemini request timeout (seconds) |
| `DEFAULT_JOB_PROVIDER` | No | provider name | `youth4work` | Default provider for searches |
| `YOUTH4WORK_BASE_URL` | No | URL | Youth4work MCP endpoint | Youth4work search endpoint |
| `JOB_PROVIDER_TIMEOUT_SECONDS` | No | float > 0 | `15` | Provider HTTP timeout (seconds) |
| `JOB_PROVIDER_MAX_RETRIES` | No | int `0–5` | `2` | **HTTP** retries for provider calls |
| `ADZUNA_APP_ID` | No | string | — | Adzuna app id (placeholder; **no adapter implemented**) |
| `ADZUNA_APP_KEY` | No | string | — | Adzuna app key (placeholder; **no adapter implemented**) |
| `ADZUNA_DEFAULT_COUNTRY` | No | 2-letter code | `us` | Adzuna default country (config only) |
| `ADZUNA_TIMEOUT_SECONDS` | No | float > 0 | `15` | Adzuna timeout (config only) |
| `ADZUNA_MAX_RETRIES` | No | int `0–5` | `2` | Adzuna retries (config only) |
| `MIN_POSTINGS_THRESHOLD` | No | int ≥ 1 | `15` | Config-level "enough results" threshold |
| `MAX_BROADEN_RETRIES` | No | int `0–2` | `2` | Config-level max search-broadening retries |
| `ANALYSIS_BATCH_SIZE` | No | int `1–200` | `200` | Max postings per LLM skill-extraction batch |
| `LOG_LEVEL` | No | log level | `INFO` | Root logging level |

Example `.env` (placeholders only):

```dotenv
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
DEFAULT_JOB_PROVIDER=youth4work
MIN_POSTINGS_THRESHOLD=15
MAX_BROADEN_RETRIES=2
ANALYSIS_BATCH_SIZE=200
LOG_LEVEL=INFO
```

### Important behaviour of thresholds
- `MIN_POSTINGS_THRESHOLD` / `MAX_BROADEN_RETRIES` are the **configuration defaults**.
- The **FastAPI backend** builds the graph with `min_postings=2` and `max_retries=2` so short
  demo runs still complete; the **CLI** exposes `--min-postings` (default `2`) and
  `--max-retries` (default `2`). This is intentional but differs from the config defaults.
- Two distinct retry mechanisms exist and must not be confused:
  - **HTTP retries** (`JOB_PROVIDER_MAX_RETRIES`): re-issue a failed HTTP request on timeout /
    429 / 5xx, with exponential backoff (tenacity).
  - **Search-broadening retries** (`MAX_BROADEN_RETRIES`): re-run a *new, broader* search when
    too few postings are returned.

### Frontend configuration (optional)
The frontend reads `VITE_API_BASE_URL`. If unset, it defaults to `window.location.origin`, and
the Vite dev server proxies `/api/*` to `http://localhost:8000`. To point at a different
backend, create `frontend/.env`:

```dotenv
VITE_API_BASE_URL=http://localhost:8000
```

---

## 10. Running the Application

### 10.1 CLI
```powershell
.venv\Scripts\Activate.ps1

# Clear request (skips clarification)
talent-market-scout run "Data Analyst" "Bangalore"

# Ambiguous request (pauses for clarification in the terminal)
talent-market-scout run "Engineer" "Texas"

# With options
talent-market-scout run "Software Engineer" "Austin" --seniority "Senior" --work-mode remote --currency USD

# List previous runs
talent-market-scout list-runs
```
Options: `--seniority/-s`, `--work-mode/-m`, `--currency/-c`, `--provider/-p`,
`--target-postings/-n`, `--min-postings`, `--max-retries`, `--thread-id`.
The equivalent module invocation is `python -m app.cli run ...`.

On completion the CLI prints the brief and the artifact directory `output/runs/<run_id>/`.

### 10.2 FastAPI backend
```powershell
.venv\Scripts\Activate.ps1
uvicorn app.api:app --reload --port 8000
```
- Health check: `http://localhost:8000/health` (and `/api/health`) → `{"status":"ok"}`.
- Interactive docs: `http://localhost:8000/docs`.

Endpoints:
| Method & path | Purpose |
|---------------|---------|
| `GET /health`, `GET /api/health` | Health/connectivity check |
| `POST /api/analyses` | Start an analysis on a fresh thread (runs in a background thread) |
| `GET /api/analyses` | List saved runs (newest first) |
| `GET /api/analyses/{run_id}` | Status, derived stages, posting count, confidence, outlook |
| `POST /api/analyses/{run_id}/resume` | Submit `{"answers": {...}}` and resume the same thread |
| `GET /api/analyses/{run_id}/report` | Saved `MarketBrief` (`brief.json`) |
| `GET /api/analyses/{run_id}/postings` | Normalized postings (`postings.json`) |
| `GET /api/analyses/{run_id}/analytics` | Deterministic analytics (`analytics.json`) |
| `GET /api/dashboard/metrics` | Metrics computed from saved run artifacts |

Notes:
- `run_id` is the LangGraph `thread_id`. Resume uses the same `run_id`.
- `POST /api/analyses` returns immediately with `status: "running"`; poll
  `GET /api/analyses/{run_id}` for progress (statuses: `running`, `clarifying`, `complete`,
  `error`).
- `POST .../resume` executes the resumed graph **synchronously** and returns once it finishes
  (so a resume call can be long-running and does not stream intermediate progress).
- CORS is currently permissive (`allow_origins=["*"]`), suitable for local development.

### 10.3 React frontend (recommended UI)
```powershell
# Terminal 1 — backend
.venv\Scripts\Activate.ps1
uvicorn app.api:app --reload --port 8000

# Terminal 2 — frontend
cd frontend
npm install      # first time only
npm run dev
```
The app runs on `http://localhost:5173` and proxies `/api/*` to the backend on port `8000`.

Pages: **Overview** (`/`), **New Analysis** (`/new-analysis`), **Report** (`/report/:runId`),
**Job Evidence** (`/evidence/:runId`), **History** (`/history`), **About** (`/about`).

### 10.4 Optional Streamlit UI
```powershell
.venv\Scripts\Activate.ps1
pip install streamlit
.venv\Scripts\python.exe -m streamlit run app/ui/main.py   # or: .\run_ui.ps1
```
Runs on `http://localhost:8501`. Preserved for reference; the React UI is preferred.

---

## 11. Testing and Linting

```powershell
.venv\Scripts\Activate.ps1

# Full test suite (verbose)
.venv\Scripts\python.exe -m pytest tests/ -v

# Quiet mode (configured default via pyproject addopts)
.venv\Scripts\python.exe -m pytest tests/ -q

# Python lint
.venv\Scripts\python.exe -m ruff check app/ tests/ scripts/

# Frontend type-check and build
cd frontend
npx tsc --noEmit
npm run build
```

The suite contains **104 tests across 13 files**, including graph workflow
(clear vs. ambiguous, interrupt/resume on the same thread), API endpoints, provider HTTP
behaviour (mocked with `respx`), analytics, skill extraction, confidence, outlook, report,
output writer, and CLI/samples.

*Verification status:* the tests are written and self-contained, but in the environment used to
author this README the terminal could not execute commands, so the results above were **not**
re-run here. A reviewer should run the commands above to confirm.

Live/manual scripts (require network and a valid Gemini key):
```powershell
.venv\Scripts\python.exe scripts/live_test_youth4work.py   # one controlled live Youth4work request
.venv\Scripts\python.exe scripts/smoke_test_gemini.py      # verify the configured Gemini model
.venv\Scripts\python.exe scripts/test_agent_flow.py        # live two-flow demonstration
```

---

## 12. Sample Outputs and Artifacts

Two genuine sample runs are included under `samples/`:

| Sample | Request | Resolved | Outcome |
|--------|---------|----------|---------|
| `samples/clear_request/` | Data Analyst, Bangalore | clear | Postings retrieved; Low confidence (small sample) |
| `samples/ambiguous_request/` | Engineer, Texas | Software Engineer, Austin | Zero postings — Youth4work US coverage limitation, disclosed explicitly |

Each run directory contains:
- `transcript.json` — full graph record (request, clarity, clarification, plan, provider
  metadata, errors, run notes, final result);
- `postings.json` — normalized, deduplicated postings;
- `analytics.json` — deterministic analytics;
- `brief.json` — validated Pydantic `MarketBrief`;
- `brief.md` — human-readable Markdown brief;
- `run_metadata.json` — run id, status, timestamps, artifact paths.

At runtime the same structure is written to `output/runs/<run_id>/`.

---

## 13. Known Limitations

- **Youth4work is India-only.** US/UK/other markets return zero postings with an explicit
  coverage limitation; the report states the limitation rather than implying no jobs exist.
- **No Adzuna adapter.** `ADZUNA_*` settings exist but no provider is implemented or registered.
- **In-memory checkpointer.** `MemorySaver` means an in-progress clarification cannot resume
  after the backend restarts (the SQLite checkpointer dependency is declared but unused).
- **Resume is synchronous.** `POST /api/analyses/{run_id}/resume` blocks until the graph
  finishes; there is no streaming of intermediate progress during a resume.
- **Threshold mismatch.** The API/CLI default to `min_postings=2` while the config default is
  `15`; this favours short demo runs.
- **`provider` field is accepted but not forwarded** by `POST /api/analyses`; only one provider
  is registered, so this has no functional impact today.
- **CORS is permissive** (`["*"]` with credentials), acceptable for local development only.
- **Small samples are common.** Few postings and sparse salary data yield Low confidence and
  omitted compensation bands, by design.
- **`finalize` node is dead code** (registered, no incoming edge).
- **Live runs require a Gemini API key** and network access; without a key, LLM-backed steps
  (clarity, tool-calling, skill extraction) cannot run.
- **Legacy Streamlit UI** (`app/ui/`) still ships alongside the React frontend.
- LangGraph may emit non-blocking deprecation warnings; these do not affect functionality.

---

## 14. License

Internal assessment project. Not licensed for redistribution.
