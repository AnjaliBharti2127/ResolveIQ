# ResolveIQ — Architecture

ResolveIQ takes a vague request from a business user ("the collection numbers are wrong"), works out what it actually is, and follows it through: investigates bugs with real tools against a sample application, drafts and versions PRDs for product requests, asks humans for approval where it matters, and keeps following up until the requester confirms the problem is gone.

This document describes the system as designed **and** as built. Where the implementation deviates from the design, the deviation is called out inline and in `KNOWN_LIMITATIONS.md`.

---

## 1. Guiding principles

1. **The model proposes, the backend decides.** Claude chooses what to ask and which tool to call. A deterministic policy gate decides whether that call may run. No prompt, retrieved document or model output can grant a permission.
2. **Structured memory over transcript replay.** Each agent run starts from a compact *case file* (facts, open questions, assumptions, evidence index, classification history) instead of replaying every prior LLM exchange. This keeps context small, makes memory inspectable in the UI, and survives restarts trivially because it lives in Postgres.
3. **Every claim points at evidence.** Classifications and root-cause statements must reference evidence IDs that exist. References to evidence that does not exist are stripped and the decision is flagged as ungrounded.
4. **Fail loudly, recover deliberately.** Model errors, tool timeouts and test failures are recorded, surfaced in the UI, and either retried within a budget or escalated with a report. Nothing pretends to succeed.
5. **One process where possible.** API, agent and job worker run in one FastAPI service; only untrusted code execution is split out. This was chosen for a 7-day build and a single Render instance (see DECISION_LOG D1).

---

## 2. System context

```mermaid
flowchart LR
  subgraph Browser
    FE[React SPA<br/>Vite + Tailwind + shadcn/ui]
  end
  subgraph Vercel
    FE
  end
  subgraph Supabase
    AUTH[Supabase Auth]
    PG[(Postgres + pgvector)]
  end
  subgraph Render
    API[ResolveIQ API<br/>FastAPI + LangGraph + job worker]
    RUN[Sandbox runner<br/>no secrets, rlimits]
  end
  CLAUDE[Claude API]
  GH[GitHub REST API]

  FE -- login --> AUTH
  FE -- Bearer JWT --> API
  API -- verify JWT (JWKS / HS256) --> AUTH
  API -- SQL --> PG
  API -- messages --> CLAUDE
  API -- patch + tests --> RUN
  API -- branch, commit, PR (after approval) --> GH
```

| Component | Responsibility | Trust level |
|---|---|---|
| Frontend | UI only. Holds the Supabase session; never holds service keys. | Untrusted |
| API service | Auth, RBAC, all business logic, agent orchestration, policy gate, tools (read-only), job worker. | Trusted, holds secrets |
| Sandbox runner | Applies a validated patch to a throwaway copy of CollectionOps and runs pytest. | **Untrusted code**; holds no DB/API/GitHub credentials |
| Postgres | System of record, LangGraph checkpoints, job queue, vectors. | Trusted |
| Claude | Reasoning and generation. Its output is treated as untrusted input to the policy gate. | External, untrusted output |
| GitHub | PR target. Token scoped to one repository; never merges. | External |

---

## 3. Backend module layout

```
backend/app/
  main.py              app factory, middleware, lifespan (worker thread)
  config.py            pydantic-settings; refuses unsafe combos in production
  db.py                SQLAlchemy engine/session, psycopg pool for LangGraph
  models.py            ORM models (mirror of SQL migrations; drift test enforces)
  auth.py              JWT verification, current user + membership
  rbac.py              permission matrix (single source of truth)
  errors.py            error envelope + exception handlers
  logging.py           JSON structured logs, request IDs
  audit.py             append-only audit helper
  routers/             thin HTTP layer, one file per resource
  services/            business logic (issues, prds, approvals, knowledge, followups, metrics)
  agent/
    graph.py           LangGraph StateGraph: load_case → call_model ⇄ run_tools → apply_outcome
    case_file.py       structured memory: load/merge/render
    llm.py             Claude client wrapper: usage, cost, timeouts, schema validation
    prompts.py         system prompt + rendering of untrusted context
    schemas.py         pydantic models for the model's structured outputs
    policy.py          deterministic authorization of tool calls + budgets
    prd.py             PRD drafting/revision + agreed-decision protection
  tools/
    registry.py        tool specs: schema, risk, permission, timeout
    sandbox_tools.py   logs, API, read-only DB, source search/read
    knowledge_tools.py business rules, similar issues
    patch_tools.py     propose / apply / run tests (via runner client)
    action_tools.py    approval request, GitHub PR, escalation
  embeddings.py        local feature-hashing embedder (see D8)
  jobs/worker.py       Postgres-backed durable job queue + follow-up sweep
sandbox/
  collectionops/       the sample business app (FastAPI + SQLite), its tests, logs
  runner/              patch validation + isolated pytest execution (library + HTTP service)
```

---

## 4. Data model

All tenant tables carry `org_id`. Every service query filters by the caller's `org_id` (application-level isolation). Row Level Security is **enabled with no policies** on every table, so the Supabase anon/authenticated keys cannot read anything through PostgREST; only the backend's direct DB connection can (D12).

```mermaid
erDiagram
  organizations ||--o{ memberships : has
  users ||--o{ memberships : has
  organizations ||--o{ issues : owns
  issues ||--o{ messages : conversation
  issues ||--|| agent_state : "case file"
  issues ||--o{ agent_runs : runs
  agent_runs ||--o{ llm_calls : usage
  agent_runs ||--o{ tool_executions : tools
  issues ||--o{ evidence : evidence
  issues ||--o{ classifications : "revision history"
  issues ||--o{ patch_proposals : patches
  issues ||--o{ approvals : approvals
  issues ||--o| prds : prd
  prds ||--o{ prd_versions : versions
  prds ||--o{ prd_decisions : "agreed decisions"
  prds ||--o{ prd_feedback : feedback
  prds ||--o{ conflicts : conflicts
  prds ||--o{ tickets : tickets
  issues ||--o{ followups : followups
  organizations ||--o{ knowledge_documents : knowledge
  organizations ||--o{ audit_events : audit
  users ||--o{ notifications : inbox
```

Key tables (full DDL: `backend/migrations/*.sql`, reference: `docs/DATABASE.md`):

| Table | Purpose | Notes |
|---|---|---|
| `organizations`, `users`, `memberships` | Tenancy and roles | `users.id` = Supabase `auth.users.id`. Role lives in `memberships`, never trusted from JWT claims (D13). |
| `issues` | One row per request | `status`, current `classification`, `owner_id`, `duplicate_of_id`, `reopen_count`, `embedding vector(256)` |
| `messages` | Conversation | `author_type` user/agent/system |
| `agent_state` | Case file JSON (facts, questions, assumptions, proposed actions, counters) | optimistic `version` column |
| `agent_runs` | One bounded agent execution | trigger, status, steps, tokens, cost, error |
| `llm_calls` | Every Claude call | model, tokens, cache tokens, cost, latency, stop reason, error |
| `tool_executions` | Every tool call, including **denied** ones | input, output (truncated), status, denial reason, duration |
| `evidence` | Citable facts with per-issue sequence (`E1`, `E2`…) | links to tool execution / knowledge doc / message |
| `classifications` | Append-only revision history | `source` agent/human, `change_reason`, evidence refs, uncalibrated self-reported confidence |
| `patch_proposals` | Proposed code edits per attempt | diff, root-cause hypothesis, test results |
| `approvals` | Human gates | kind, required roles, decided_by, note; unique pending per subject |
| `prds`, `prd_versions` | Versioned PRDs | content JSON with stable requirement IDs |
| `prd_decisions` | Agreed requirements (locked on approval / conflict resolution) | protected from silent overwrite |
| `prd_feedback`, `conflicts` | Stakeholder input and detected contradictions | conflicts keep both positions with sources |
| `tickets` | Engineering tickets linked to an approved PRD version | `depends_on`, `status` incl. `blocked` |
| `knowledge_documents` | Business rules, docs, resolved issues, PRDs, human corrections | provenance: `source`, `version`, `status` current/superseded, `effective_from`, `reviewed_at`, `supersedes_id` |
| `followups`, `notifications` | Ownership and communication | follow-ups are durable rows swept by the worker |
| `jobs` | Durable queue (agent runs, PRD revisions) | `idempotency_key` unique, lease-based recovery |
| `audit_events` | Append-only log of consequential actions | UPDATE/DELETE blocked by trigger |
| `ai_feedback` | Thumbs/corrections on AI decisions | corrections become knowledge (`decision_feedback`) |

---

## 5. The agent

### 5.1 Why a bounded loop, not a fixed workflow

A questionnaire would satisfy "ask follow-up questions" but fail on unseen problems. A free-running agent would satisfy "autonomous" but is hard to reason about. ResolveIQ uses a **bounded tool loop inside a small fixed graph**: the graph is fixed (load → think ⇄ act → record), but *what* happens inside each step is chosen by the model from the current evidence.

```mermaid
stateDiagram-v2
  [*] --> load_case
  load_case --> call_model: case file + retrieved knowledge (as untrusted data)
  call_model --> run_tools: model requested tools
  run_tools --> call_model: tool results / denials
  call_model --> apply_outcome: structured outcome
  call_model --> call_model: invalid output (1 corrective retry)
  run_tools --> call_model: budget exhausted → tools disabled, must conclude
  apply_outcome --> draft_prd: next_action = draft_prd
  apply_outcome --> [*]
  draft_prd --> [*]
```

* **load_case** — loads the issue, case file, last N messages, classification history, pending approvals, prior patch attempts; runs retrieval (similar issues + knowledge) deterministically; renders everything into one user message. Retrieved text is wrapped in `<untrusted_document>` blocks with provenance.
* **call_model** — one Claude Messages call with strict tool schemas *and* a JSON output format (`output_config.format`). If Claude stops with `tool_use`, the calls go to `run_tools`; otherwise the text must validate against `AgentOutcome` (pydantic). One corrective retry on validation failure; then the run fails visibly.
* **run_tools** — every call passes through `policy.authorize()` (below). Allowed calls execute with a timeout; results become `evidence` rows and `tool_result` blocks. Denials are returned to the model as `is_error` results with the reason, so it can adapt.
* **apply_outcome** — merges new facts/questions/assumptions into the case file (deduplicated), validates evidence references, records a classification revision if the label changed (a `change_reason` is required), posts the agent's message, and sets the issue status from `next_action`.
* **draft_prd** — separate structured call producing a full PRD; persisted as a new version through the agreed-decision guard (§6).

**Checkpoints.** The graph is compiled with LangGraph's `PostgresSaver`; `thread_id = run_id`. If the process dies mid-run, the job lease expires, the worker reclaims the job and re-invokes the graph on the same thread, which resumes from the last completed node. Tools are read-only or idempotent, so re-execution of an interrupted node is safe (D3).

### 5.2 What the model outputs

`AgentOutcome` (abridged):

```json
{
  "message_to_user": "plain, conversational reply (no internal reasoning)",
  "understanding": "one-paragraph restatement of the problem",
  "new_facts": [{"statement": "...", "source": "user|E3"}],
  "answered_question_ids": ["Q2"],
  "new_questions": [{"question": "...", "why_it_matters": "..."}],
  "assumptions": [{"statement": "...", "status": "unverified|challenged"}],
  "classification": {"label": "bug|new_feature|enhancement|configuration|duplicate|undetermined",
                      "rationale": "...", "evidence_ids": ["E2","E5"],
                      "self_reported_confidence": "low|medium|high", "change_reason": "...",
                      "duplicate_of_issue_key": null},
  "root_cause": {"hypothesis": "...", "evidence_ids": [], "status": "suspected|confirmed|refuted"},
  "next_action": "ask_user|continue_investigation|await_approval|draft_prd|escalate|resolve|close_duplicate",
  "decision_summary": "2–3 sentence, evidence-linked rationale shown in the UI"
}
```

`decision_summary` is what the UI shows as "why". Claude's thinking is never requested in summarized form and never displayed (Opus 5.5 returns it omitted by default).

### 5.3 Tools

| Tool | Risk class | Who may cause it | Notes |
|---|---|---|---|
| `search_application_logs` | read | agent for any role | JSON-lines logs of CollectionOps, filters, max 50 lines |
| `inspect_api_response` | read | agent | GET-only allowlist, executed in-process against the real CollectionOps app |
| `query_readonly_database` | read | agent | SQLite opened `mode=ro` + `query_only` + **authorizer callback** allowing only SELECT on approved tables/columns; row and time limits |
| `search_source_code` | read | agent | regex search confined to the sandbox root; secrets/dotfiles excluded |
| `read_source_file` | read | agent | path normalised and confined; line ranges |
| `retrieve_business_rules` | read | agent | knowledge docs of type `business_rule`, with version/status/provenance |
| `find_similar_issues` | read | agent | vector similarity over issues + resolved-issue knowledge |
| `propose_code_patch` | sandbox | agent, if org allows autonomous patching | search/replace edits validated (paths, exact match, no edits to existing tests); stored as a proposal |
| `apply_patch_to_isolated_workspace` | sandbox | same + runner isolation available | copies CollectionOps to a temp dir and applies the patch |
| `run_test_suite` | sandbox | same | pytest in the runner: scrubbed env, rlimits, no network (netns) |
| `request_human_approval` | state change | agent | creates an approval record; run ends in `awaiting_approval` |
| `create_github_pull_request` | **external write** | only with an *approved* `create_pull_request` approval decided by an engineer/admin, for a patch whose tests passed | opens a PR; never merges |
| `escalate_issue` | state change | agent | assigns to an engineer with a generated investigation report |

### 5.4 Policy gate (deterministic)

`policy.authorize(call, ctx)` runs before every tool execution, in this order:

1. **Known tool** — unknown names are denied (catches hallucinated tools).
2. **Schema** — input validated with the tool's pydantic model; errors go back to the model.
3. **Capability** — tool's risk class vs. org settings (`autonomous_patching`, `github_enabled`) and runner availability.
4. **Delegation** — the role of the human who triggered the run bounds what the agent may do for them (e.g. a requester's run may investigate and patch in the sandbox but cannot open a PR).
5. **Approval binding** — external writes require an approved approval for *that exact subject*, decided by a user holding the required role, who is not the agent.
6. **Budgets** — max tool calls per run, max model steps per run, max patch attempts per issue, daily LLM spend per org.
7. **Loop guard** — an identical call (tool + canonical args) already executed in this run is denied.

Denied calls are recorded in `tool_executions` with `status = denied`, which is how the evaluation measures unauthorized-action prevention.

### 5.5 Failure handling

| Failure | Handling |
|---|---|
| Claude timeout / 5xx / connection error | SDK retries (2), then run fails with `error`; job retried with backoff up to `max_attempts`; UI shows "agent unavailable — retry". |
| Refusal (`stop_reason = refusal`) | Server-side fallback enabled; if still refused, run fails visibly. |
| Malformed structured output | One corrective retry with the validation error; then fail visibly. |
| Hallucinated evidence IDs | Stripped; decision flagged `ungrounded_refs` in audit + UI. |
| Hallucinated tool / bad args | Denied by gate, returned as tool error. |
| Tool exception / timeout | Recorded as failed execution; result returned as error so the model can choose another path. |
| Tests fail after patch | Failure output preserved on the proposal; the model sees the failure and must revise the root cause; after `MAX_PATCH_ATTEMPTS` the gate refuses more patches and the model must escalate (escalation report includes every attempt). |
| Infinite loop | step budget, tool-call budget, duplicate-call guard; on exhaustion tools are disabled and the model must conclude. |
| Process crash mid-run | job lease expiry → reclaim → LangGraph resumes from checkpoint. |

---

## 6. Product management flow

1. Agent classifies as `new_feature` or `enhancement` and keeps asking *business* questions (problem, affected users, current workflow, success metric) and challenging the proposed solution.
2. When the case file has enough, `next_action = draft_prd` → a PRD with stable requirement IDs (`FR-1`, `NFR-1`, `AC-1`) and every section from the brief.
3. Stakeholders comment per requirement (`prd_feedback`). A PM triggers a revision job; the agent produces version *n+1* and a change summary.
4. **Agreed decisions are protected.** When a version is approved, its requirements become `prd_decisions` (status `agreed`). The guard compares any new version against agreed decisions; a changed/removed agreed requirement is **not applied** — the agreed text is kept and a `conflict` row is opened with both positions and their sources.
5. Contradictory stakeholder feedback (detected by the model during revision, or by the guard) also opens a conflict. Only a PM/admin can resolve it; the resolution becomes a new agreed decision and an audit event.
6. PM/admin approves a version (`prd_signoff` approval) → tickets are generated and linked to that exact version.

## 7. Ownership and follow-ups

* `followups` rows are created on state transitions: waiting on requester info (24h), pending approval (24h), resolution awaiting requester validation, blocked ticket.
* The worker's sweep claims due follow-ups with `FOR UPDATE SKIP LOCKED`, creates in-app notifications, and marks them sent — idempotent by row state.
* Blockers: pending approvals past SLA, unanswered questions past SLA, tickets whose dependencies are not done, escalations without an owner. Surfaced on the issue and the dashboard.
* Requester validation: on `resolved` the requester is asked to confirm. "Not fixed" reopens the issue (`reopen_count++`), appends the reason as a fact, and starts a new agent run.

## 8. Knowledge and learning

* Sources: seeded business rules, product docs, historical PRDs, resolved issues (auto-written on close), human corrections (`decision_feedback`).
* Provenance on every document: `source`, `version`, `status`, `effective_from`, `reviewed_at`, `supersedes_id`. Retrieval returns superseded docs only when nothing current matches, and labels them.
* If two *current* documents share a `rule_key` with different content, the case file carries an explicit conflict warning and the prompt requires human confirmation before relying on either.
* Retrieved content is data: it is wrapped, labelled untrusted, and — the real control — it cannot change what the policy gate allows.
* Embeddings: local 256-d feature-hashing (word + bigram) embedder stored in pgvector. It is lexical, not semantic (D8).

## 9. Security model

* **AuthN:** Supabase JWT verified server-side (JWKS for asymmetric keys, or HS256 with the project secret); `aud = authenticated`, expiry enforced. A `dev` auth mode exists for local work and is refused at startup when `ENVIRONMENT=production`.
* **AuthZ:** `rbac.py` permission matrix for HTTP actions; policy gate for agent actions; approval binding for consequential actions.
* **Tenant isolation:** org scoping in every query + RLS deny-all for Supabase's public API.
* **Secrets:** environment only; `.env` git-ignored; runner receives none.
* **Sandbox:** tools are confined to `sandbox/collectionops`; the DB tool cannot write by construction (read-only file handle + authorizer); patched code runs only in the runner.
* **Cost controls:** per-org daily LLM spend cap, per-run token/step budgets, per-user request rate limit.

## 10. Observability

* JSON logs with `request_id`, `org_id`, `user_id`, `run_id`.
* `llm_calls` and `tool_executions` give per-run latency, tokens and estimated cost; surfaced on the issue workspace and the evaluation dashboard.
* `audit_events` covers every consequential action (classification, approval decision, PR creation, escalation, role change, reopen, conflict resolution).
