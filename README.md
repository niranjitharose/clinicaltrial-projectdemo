# RegiTrace (mini working model)

A multi-agent system that flags possible research-integrity gaps in clinical trial registry entries.
It compares what a trial **registered** with what was **published**, explains what may be missing,
and lets a human reviewer confirm each finding. Reviewer decisions are saved and change later runs.

> The trials in this demo are **synthetic (fictional)**, shaped like ClinicalTrials.gov and PubMed records.
> Findings are flags for human review, never proof of misconduct.

## Stack
| Part | Technology |
|---|---|
| Front end | React + Vite |
| Back end | Python + FastAPI |
| Database | SQLite (file `backend/regitrace.db`, created automatically) |
| Agent coordination | LangGraph |
| AI explanations | Optional free local model via Ollama; rule-based text if it is not running |

## How to run

### 1. Backend (terminal 1)
```bash
cd backend
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```
On start, 20 additional fictional trials are added to the database without changing existing reviews.
The original 12 remain checked; the 20 new trials show as **Not checked** until you open one and run
its audit. The dashboard puts unchecked trials first and shows the remaining unchecked count.

### 2. Frontend (terminal 2)
```bash
cd frontend
npm.cmd install
npm.cmd run dev
```
Open http://localhost:5173

### Optional: local language model for the AI analysis
Install Ollama (free), then `ollama pull llama3.2`. RegiTrace detects it automatically.
Without it the AI analysis is still produced from built-in explanation templates. The sidebar shows which is used.
Environment variables: `REGITRACE_MODEL` (default `llama3.2`), `REGITRACE_LLM=off` to disable.

### Test the core logic without the web server
```bash
cd backend
python test_core.py
```

## How the six features map to the code
| Feature | Where |
|---|---|
| 1. Dashboard | `frontend/src/pages/Dashboard.jsx`, `GET /api/stats` |
| 2. Trial investigation | `pages/Investigate.jsx`, `GET /api/trials`, `GET /api/trials/{id}`, `POST /api/trials/{id}/audit` |
| 3. Outcome comparison | `compare_outcomes()` in `backend/agents.py`, "Outcome comparison" tab |
| 4. AI analysis | `build_analysis()` in `agents.py` (+ `llm.py`), "AI analysis" tab |
| 5. Review section | `ReviewControls` in `components/ui.jsx`, `pages/ReviewQueue.jsx`, `POST /api/findings/{id}/review` |
| 6. Memory | `reviews` table, `get_memory()` in `db.py`, `merge_findings()` in `agents.py`, `pages/Memory.jsx` |

## The workflow (LangGraph, `backend/graph.py`)
```
START -> supervisor -> [ the selected agents run in parallel ] -> merge -> ai_analysis -> END
```
* **supervisor**: filter-first. SQL fetches only the trial and related peers (same sponsor or condition); agents that cannot apply (for example no publication to compare) are skipped.
* **six agents** (`backend/agents.py`):
  1. Broken Promises: registered vs published outcomes (missing, time point changed, added).
  2. Missing Results: finished trials with no results and no publication, or terminated with no reason.
  3. Track Record: a sponsor's history of unreported trials.
  4. Pattern Finder: similar trials (cosine similarity on title, condition and outcomes) with the same gap.
  5. Side Effect Checker: serious adverse events in the registry that the publication does not mention.
  6. Timeline Analyst: delays, overdue trials, repeated date changes, outcomes amended after the start.
* **merge**: applies memory to each finding's confidence, then computes a 0 to 100 risk score.
* **ai_analysis**: plain-language explanation of what may be missing and the next step.

## How memory works
Every review decision is stored in the `reviews` table (episodic memory). For each `agent:finding-type`,
the system counts valid and false-positive decisions and learns a confidence factor (procedural memory):
mostly false positives lowers confidence, mostly valid raises it. Findings below 70% confidence are marked
"Low confidence: please review". If the same trial is audited again, an earlier decision on the same kind
of finding is carried forward and tagged "From memory".

## Roles, search and filters
* The **User / Reviewer** switch in the sidebar models the workflow. A **user** browses trials, reads the comparison and AI analysis, and clicks **Flag for review**. A **reviewer** sees the **Review queue** (user flags plus low-confidence findings) and marks each one valid, false positive or inconclusive. The user then sees the decision on the trial.
* **Trial investigation** has a search bar and filters for research area, status, risk, publication and review state. Each trial has a **Review history** tab, and **Memory and history** shows all decisions.
* No paid API keys are needed. Everything runs on bundled demo data. If Ollama is not running, explanations are rule-based. "Open in ClinicalTrials.gov" is a link; real registry import is not included.
* All analyses are illustrative and are not clinical or research-misconduct determinations.

## Suggested demo for your guide
1. **Dashboard**: show 32 trials total, 12 checked, and 20 not yet audited.
2. Open one of the unchecked DEMO-0013–DEMO-0032 trials and run its audit to show the count changing.
3. **Outcome comparison**: the HbA1c outcome in DEMO-0001 was registered at week 24 but reported at 12 weeks.
4. **Findings**: show serious adverse events missing from the abstract and an outcome amended after the start.
5. **AI analysis** and **Agent activity**: show which agents ran, which were skipped and why.
6. **Review queue**: mark DEMO-0003's "Sponsor has a poor reporting history" as *false positive*.
7. **Memory**: show the saved rule, then re-run audits with memory and compare a later finding.

## Limits (be upfront about these)
* Demo data is synthetic. The ingestion module for the real ClinicalTrials.gov and PubMed APIs is not part of this mini model.
* Publication checks use abstracts and outcome lists only, not full text.
* Outcome matching is keyword-based. Semantic (embedding) matching with sentence-transformers and pgvector is the planned upgrade.

## Deploy a live demo

The root `Dockerfile` builds the React site and serves it together with FastAPI, so one web service can host the full demo.

1. In Render, choose **New → Web Service** and connect this GitHub repository.
2. Leave **Root Directory** blank. Set **Language** to **Docker** and choose the **Free** instance for a classroom demo.
3. Deploy. Render builds from the root `Dockerfile`; no separate build or start command is needed.
4. When deployment finishes, open the `onrender.com` URL and share it with your mentor.

The free service can sleep after 15 minutes without visits, and its local SQLite file is temporary. This means the first visit after idle may take about a minute, and saved review decisions can reset after a restart or sleep. The synthetic trial data is recreated on startup.
