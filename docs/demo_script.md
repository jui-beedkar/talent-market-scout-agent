# Demo Script — Talent Market Scout (2–3 Minutes)

## 1. Explain the Hiring Market Problem (30 seconds)

"Hiring teams need to know: how many employers are hiring for this role in this city, what skills are in demand, what salary bands to budget, and whether the market is favourable, competitive, or hard to fill. Job boards give raw listings — not synthesis. This agent answers those questions with real data, real LLM analysis, and a human-in-the-loop step for ambiguous requests."

---

## 2. Show a Clear Request That Skips Clarification (45 seconds)

**Command:**
```powershell
talent-market-scout run "Data Analyst" "Bangalore"
```

**What happens:**
- The CLI starts the LangGraph workflow with `role="Data Analyst"`, `location="Bangalore"`.
- Gemini assesses the request as clear (specific role + city) → skips `interrupt()`.
- `search_jobs` calls the Youth4work API (India) → retrieves real postings.
- `analyze_market` computes analytics: 2 postings, 1 employer (Target Corporation), skills (Data Analysis, SQL Server, etc.).
- Confidence = **Low** (only 2 postings — small sample).
- Outlook = **Hard to fill** (provisional).
- Brief written to `output/runs/<run_id>/brief.json` and `brief.md`.

**Show:** Terminal output with the final brief, then open `brief.md` to show the Markdown report.

---

## 3. Show an Ambiguous Request Pausing for Human Input (45 seconds)

**Command:**
```powershell
talent-market-scout run "Engineer" "Texas"
```

**What happens:**
- Gemini assesses "Engineer in Texas" as ambiguous (broad role, state-level location).
- Graph pauses via `interrupt()` and displays clarification questions:
  1. What specific type of engineering role?
  2. Which city in Texas?
- CLI prompts the user to answer each question.

**User input:**
- Question 1: `Software Engineer`
- Question 2: `Austin`

**Resume:**
- `Command(resume={"discipline": "Software Engineer", "city": "Austin"})` on the same `thread_id`.
- Graph re-enters `plan_search` with refined role/location.
- `search_jobs` calls Youth4work with `country="us"` → **blocked**: Youth4work covers India only.
- Coverage limitation recorded, zero postings retrieved.

---

## 4. Show the Generated Brief (30 seconds)

**Sample B brief (`samples/ambiguous_request/brief.md`):**

```
# Talent Market Brief: Software Engineer in Austin

## Executive Summary
No job postings were retrieved for Software Engineer in Austin. Because the market
returned zero postings, no salary, skill, or demand analysis can be computed.

## Hiring Outlook
- Label: Hard to fill
- Reason: No job postings were retrieved ... outlook is provisional.
```

**Key points to emphasize:**
- Zero postings ≠ "no jobs exist." It means "no data retrievable from the configured provider."
- Youth4work is India-only; the US market is not covered.
- The report makes **no unsupported market claims** — confidence Low, outlook provisional.

---

## 5. Show Source Limitations and Confidence (15 seconds)

Point to the `Limitations and Assumptions` section in `brief.md`:
- "Source coverage limitation: youth4work covers IN only and does not support requested market 'US'."
- "No postings were retrieved for the requested market; no comparative analytics can be computed."
- Confidence = Low with explanation.

---

## 6. Exact Commands to Run

```powershell
# Setup (one-time)
.venv\Scripts\Activate.ps1
pip install -e .
copy .env.example .env
# Edit .env: set GEMINI_API_KEY

# Sample A — clear request
talent-market-scout run "Data Analyst" "Bangalore"

# Sample B — ambiguous request (pause, then answer questions)
talent-market-scout run "Engineer" "Texas"

# List all runs
talent-market-scout list-runs

# Run tests
python -m pytest tests/ -v

# Lint
python -m ruff check app/ tests/ scripts/
```

## Sample Artifact Locations

- `samples/clear_request/` — Data Analyst / Bangalore (2 postings, Low confidence)
- `samples/ambiguous_request/` — Software Engineer / Austin (0 postings, US coverage limitation)

Each contains: `transcript.json`, `postings.json`, `analytics.json`, `brief.json`, `brief.md`, `run_metadata.json`.
