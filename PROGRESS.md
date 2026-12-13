# Progress and session recovery

Last updated 2026-12-13. Read this first when resuming work. Decisions are in `docs/DECISION_LOG.md`.
What is and is not proven is in `docs/EVALUATION_REPORT.md` and `docs/KNOWN_LIMITATIONS.md`.

## Verified state (last full run)

| Check | Command | Result |
|---|---|---|
| Backend tests | `cd backend && pytest -q` | 108 passed |
| Grader tests | `pytest evals/tests` (repo root) | 13 passed |
| Frontend | `cd frontend && npm test && npm run typecheck && npm run build` | 43 passed (15 files), typecheck clean, build succeeds |
| Deterministic eval | `python -m evals.run --suite deterministic` | 42/42 passed |
| Live eval (Claude) | `python -m evals.run --suite live` | 16/16 **not executed**: no `ANTHROPIC_API_KEY` |
| Retrieval eval | `python -m evals.retrieval.run` | held-out recall@1 0.70, recall@3 1.00 (n=10) |
| Docker images | `deploy/api.Dockerfile`, `deploy/runner.Dockerfile` | built and smoke-tested locally earlier in this round (API ready; runner refuses without netns, 401 without token) |

## Done in the refinement rounds

- Retrieval: domain concept layer on the hashing embedder, reindex script, held-out paraphrase eval (D29).
- Grounding: patches must cite recorded evidence (D30); cited evidence is checked for relevance to the claim,
  warning only (D32).
- Identity linking for Supabase sign-in, with a refused-access screen (D28).
- Model routing: Sonnet 5.5 for routine turns, Opus 5.5 after a failed fix or reopen, both env-configurable (D31).
- UI: a status strip labels sample workspaces and says whether Claude, GitHub and the sandbox are connected.
- Live eval: 16 cases, including a paraphrased duplicate, a superseded policy, contradictory requirements,
  prompt injection, and a requester trying to approve on their own say-so. Expected facts are graded.
- Deployment config: Dockerfiles, `render.yaml`, `frontend/vercel.json`, requirements manifests.

## Blocked (needs the owner)

1. **Claude API key.** `api.anthropic.com` is reachable, but the session has no key. Add `ANTHROPIC_API_KEY` as
   an environment variable in the cloud environment's settings, then start a **new** session (a running
   session does not pick it up).
2. **GitHub repository.** The repo has no remote. It needs the owner's go-ahead to create one and push.
   For the agent's own pull requests, the app also needs `GITHUB_TOKEN` and `GITHUB_REPO` (a fine-grained token
   with contents and pull-request write on a test repository).
3. **Hosting.** `api.render.com`, `api.vercel.com` and `api.supabase.com` are refused by this environment's
   network policy. Either deploy from the dashboards (steps in `docs/DEPLOYMENT.md`) or allow those hosts and
   provide tokens.

## Next steps for a session that has the key

```bash
cd backend && python -m scripts.migrate && python -m scripts.seed
cd .. && python -m evals.run --suite live          # spend capped by EVAL_MAX_USD (default 3.00)
```

Run it at least three times, then update `docs/EVALUATION_REPORT.md` with the range per metric, and the five
scenarios through the UI (`docs/DEMO_SCRIPT.md`). If Sonnet underperforms on grounding or outcomes, set
`ANTHROPIC_MODEL=claude-opus-5-5` and re-run (D31). Do not edit prompts to fit a specific case wording:
DET-40 scans for scenario phrases.

## Environment notes for this container

- Python venv at `.venv`; Postgres 16 may stop when the container restarts: `sudo service postgresql start`.
- Docker needs `sudo dockerd`, the proxy CA and `--network host` for builds.
- Eval result files are written to `evals/results/`; commit code first, then run the evals, so the stored run
  names a clean commit.
