# ResolveIQ — working notes for Claude Code

ResolveIQ is an AI agent platform that takes vague business requests, classifies them, investigates bugs with real tools against a sample app (CollectionOps), drafts versioned PRDs, gates consequential actions behind human approval, and follows issues through to closure.

Read `docs/ARCHITECTURE.md` before changing anything structural. Decisions and their reasons are in `docs/DECISION_LOG.md` — add an entry when you make a new one.

## Layout
- `backend/` FastAPI app (`app/`), SQL migrations (`migrations/`), scripts, tests
- `backend/app/agent/` the agent: `graph.py` (LangGraph), `policy.py` (deterministic gate), `prompts.py`, `schemas.py`, `case_file.py`, `prd.py`
- `backend/app/tools/` the 13 agent tools
- `sandbox/collectionops/` sample business app with documented defects (`DEFECTS.md`)
- `sandbox/sandbox_runner/` isolated patch + pytest execution
- `frontend/` React + Vite + TS + Tailwind + hand-written shadcn/ui
- `evals/` evaluation cases, runner, stored results

## Commands
```bash
# backend (from repo root)
source .venv/bin/activate
cd backend && python -m scripts.migrate && python -m scripts.seed      # DB setup
uvicorn app.main:app --reload --port 8000                               # API + worker
pytest -q                                                               # deterministic tests

# frontend
cd frontend && npm install && npm run dev       # :5173
npm run typecheck && npm test && npm run build

# evaluation
python -m evals.run --suite deterministic       # always runnable
python -m evals.run --suite live                # needs ANTHROPIC_API_KEY
```

## Rules that must not be broken
- The LLM never authorizes anything. Every tool call goes through `agent/policy.py`. Do not add a tool without a registry entry (risk class, permission, timeout).
- No scenario-specific logic. Nothing may branch on the wording of the five demo scenarios.
- No fake success. If an integration is not configured (GitHub, Claude, runner), return an explicit error and record it.
- Never expose model reasoning. Show `decision_summary`, evidence and actions.
- Every tenant query filters by `org_id`. Use the helpers in `services/`, not raw unscoped queries.
- Consequential actions write an `audit_events` row.
- Schema changes: add a new numbered SQL migration and update `models.py`; the drift test will fail otherwise.
- Secrets only via env. Never commit `.env`.
- Patched code runs only in the runner's jail (`sandbox_runner/jail.py`, D33). Never add a code path that executes
  patches outside `execute.run_tests`, and never weaken `tests/test_sandbox_containment.py`.
- Consequential steps need verified evidence: a PR approval goes through `grounding.sufficiency()` (D34).
- Read `PROGRESS.md` first when resuming; it lists what is verified, blocked and next.

## How to change agent behaviour (live-interview cheat sheet)
- Tone/questions/classification guidance → `agent/prompts.py` (`SYSTEM_PROMPT`).
- What the model may return → `agent/schemas.py` (`AgentOutcome`); update `apply()` in `graph.py` if you add fields. What an outcome may change is decided in `apply()` too.
- Budgets (steps, tool calls, patch attempts, spend) → `config.py` / env.
- Who may do what → `rbac.py` (HTTP) and `agent/policy.py` (agent tools).
- Add a graph step → `graph.py` `build_graph()`; add a node and an edge.
