# Talent Market Scout — React Frontend

Professional React + TypeScript frontend for the Talent Market Scout agent,
replacing the Streamlit UI. Connects to the existing LangGraph-powered
FastAPI backend.

## Design
- **React 18 + TypeScript + Vite**
- **Tailwind CSS** with a shadcn/ui design system (Radix primitives)
- **Recharts** for salary/employer/skills charts
- **react-router-dom** for client-side routing
- **react-hook-form + zod** for form validation
- Clean white/light-neutral background, dark navy sidebar, blue primary actions,
  subtle borders, restrained shadows, responsive layout.

## Pages
| Route | Page |
|-------|------|
| `/` | Overview dashboard — real metrics from completed run artifacts |
| `/new-analysis` | Hiring request form, agent activity, clarification, completion |
| `/report/:runId` | Market intelligence report (executive summary, outlook, demand, compensation, skills, confidence, recommendations, limitations, job evidence) |
| `/evidence/:runId` | Searchable, filterable table of retrieved job postings |
| `/history` | Previous analyses with status, postings, confidence, outlook |
| `/about` | Product, workflow, methodology, limitations, stack |

## 1. Install frontend dependencies

```powershell
# From the repository root
cd frontend

# Install dependencies
npm install
```

This installs React, TypeScript, Vite, Tailwind CSS, shadcn/ui, Recharts, and
routing/form libraries. Node.js 18+ is required (tested with Node 24).

## 2. Start the FastAPI backend

The frontend talks to the existing Python backend over HTTP. From the
repository root (with the virtual environment activated):

```powershell
# Activate the venv (PowerShell)
.venv\Scripts\Activate.ps1

# Ensure dependencies are installed (FastAPI, uvicorn are now part of the project)
pip install -e .

# Configure environment (copy example and set your Gemini API key)
copy .env.example .env
# Edit .env and set GEMINI_API_KEY

# Start the FastAPI backend
uvicorn app.api:app --reload --port 8000
```

The backend API is available at `http://localhost:8000` with interactive docs at
`http://localhost:8000/docs`.

## 3. Start the React frontend

```powershell
cd frontend

# Start the Vite dev server
npm run dev
```

The frontend runs on `http://localhost:5173` (or the next available port) and
proxies API calls to the backend at `http://localhost:8000` by default.

To point the frontend at a different backend, set `VITE_API_BASE_URL`:

```powershell
# .env inside frontend/
VITE_API_BASE_URL=http://localhost:8000
```

## 4. Required environment variables

Backend (`.env` at repository root):

| Variable | Required | Description |
|----------|----------|-------------|
| `GEMINI_API_KEY` | Yes | Gemini API key (clarity assessment, skill extraction) |
| `GEMINI_MODEL` | No | Default: `gemini-3.5-flash-lite` |
| `DEFAULT_JOB_PROVIDER` | No | Default: `youth4work` |
| `YOUTH4WORK_BASE_URL` | No | Youth4work Jobs API endpoint |

Frontend (`frontend/.env`, optional):

| Variable | Required | Description |
|----------|----------|-------------|
| `VITE_API_BASE_URL` | No | Backend base URL (default: `http://localhost:8000`) |

## 5. How the frontend communicates with LangGraph

The frontend does **not** call LangGraph directly. It calls the FastAPI backend
(`app/api/__init__.py`), which owns a single, long-lived compiled LangGraph
`StateGraph` with a `MemorySaver` checkpointer — the same graph the CLI uses.

Flow:
1. `POST /api/analyses` — starts a new analysis on a fresh LangGraph thread
   (`thread_id` is exposed to the client as `run_id`). The graph runs in a
   background thread so the HTTP request returns immediately.
2. If the graph reaches LangGraph's `interrupt()` (clarification required),
   the run status becomes `clarifying` and the response includes
   `interrupt_payload` with the agent's actual questions (`role`, `location`,
   `ambiguities`, `questions`).
3. `GET /api/analyses/{run_id}` — polls for progress. Returns the derived
   stage/stages from the actual backend state (never simulated), posting count,
   confidence level, and hiring outlook.
4. `POST /api/analyses/{run_id}/resume` — submits clarification answers and
   resumes the **same** graph thread via `Command(resume=...)`. The checkpointer
   preserves thread state across requests.
5. `GET /api/analyses/{run_id}/report` — returns the saved `MarketBrief`
   (`brief.json`).
6. `GET /api/analyses/{run_id}/postings` — returns normalized, deduplicated
   postings (`postings.json`).
7. `GET /api/analyses/{run_id}/analytics` — returns deterministic analytics
   (`analytics.json`).
8. `GET /api/dashboard/metrics` — metrics computed strictly from saved run
   artifacts (`output/runs/*/run_metadata.json`).
9. `GET /api/analyses` — lists saved runs (newest first).

The frontend polls `/api/analyses/{run_id}` while an analysis is running and
renders the actual stages returned by the backend.

## 6. How clarification and resume work

1. User submits a hiring request via `/new-analysis`.
2. Backend runs `intake_clarity` → Gemini assesses clarity.
3. If ambiguous, the `clarify` node calls LangGraph `interrupt()` and halts.
   The API returns `status: "clarifying"` plus `interrupt_payload.questions`.
4. Frontend renders the actual questions. User answers and clicks
   "Submit answers & continue".
5. Frontend calls `POST /api/analyses/{run_id}/resume` with `{ answers: {...} }`.
6. Backend resumes the **same thread** with `Command(resume=answers)`. The
   graph re-enters `clarify`, now with `clarification_answers`, and proceeds to
   `plan_search` → search → analysis → report.
7. The `run_id` (thread ID) is stable across pause/resume, so page refreshes
   resume the correct analysis via `GET /api/analyses/{run_id}`.

## Data integrity

Dashboard metrics are computed strictly from actual completed run artifacts in
`output/runs/`:
- **Completed analyses** = runs with `status == "completed"` AND `total_postings > 0`.
- **Total postings** = sum across completed analyses.
- **Markets analyzed** = distinct (role, location) pairs across completed analyses.
- **Zero-posting runs** (completed, 0 postings) and failed runs are excluded from
  headline metrics and reported separately. A zero-posting report explicitly
  states that no postings were retrieved and does not imply no jobs exist in the
  market.
- Salary/skill charts render only when sufficient underlying data exists.

## Verification

```powershell
# Backend tests (includes the new API tests)
.venv\Scripts\python.exe -m pytest tests/ -q

# Backend lint
.venv\Scripts\python.exe -m ruff check app/ tests/ scripts/

# Frontend type check
cd frontend
npx tsc --noEmit

# Frontend production build
npm run build
```

The existing Streamlit UI (`app/ui/`) and CLI (`talent-market-scout`) are
preserved and unchanged.
