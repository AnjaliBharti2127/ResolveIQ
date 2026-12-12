# Requirements Traceability Matrix

Each row maps a requirement from the assignment PDF to where it is implemented and how it is verified. **Status** is updated as work lands: ⬜ planned · 🟡 partial · ✅ implemented + verified by an automated test · 🔵 implemented, verified manually or only by live LLM eval.

| ID | Requirement (PDF §) | Design element | Verification | Status |
|---|---|---|---|---|
| A1 | Understand intent (2A) | `AgentOutcome.understanding`, case file | live eval: intent cases | ⬜ |
| A2 | Identify missing information (2A) | `new_questions`, open-question tracking | live eval | ⬜ |
| A3 | Contextual follow-up questions (2A) | model-chosen questions, no questionnaire | live eval: unseen inputs | ⬜ |
| A4 | Challenge assumptions (2A) | `assumptions[]` with `challenged` status | live eval | ⬜ |
| A5 | Remember previous responses (2A) | case file persisted in `agent_state`; last N messages | deterministic: persistence after restart | ⬜ |
| A6 | Avoid redundant questions (2A) | answered questions rendered; duplicate-question filter in `case_file.merge` | deterministic dedupe test + live redundant-question rate | ⬜ |
| A7 | Decide when information is sufficient (2A) | `next_action` chosen by model | live eval | ⬜ |
| A8 | No predefined questionnaire (2A) | no scenario-specific code paths (grep check in eval) | code review + unseen-input eval | ⬜ |
| B1 | Classify into 5 categories (2B) | `classification.label` enum | live classification accuracy | ⬜ |
| B2 | Explain classification (2B) | `rationale` + `evidence_ids` + `decision_summary` | deterministic: evidence refs validated | ⬜ |
| B3 | Revisit classification (2B) | `classifications` revision history with `change_reason` | deterministic + scenario 3 live | ⬜ |
| C1 | Expected vs actual behaviour (2C) | facts/questions; prompt guidance | live eval | ⬜ |
| C2 | Collect technical + business context (2C) | tools + `retrieve_business_rules` | tool tests | ⬜ |
| C3 | Reproduce where possible (2C) | `inspect_api_response`, `run_test_suite` | tool tests | ⬜ |
| C4 | Investigate logs, APIs, DB, code (2C) | 5 read tools against CollectionOps | tool tests | ⬜ |
| C5 | Identify root causes (2C) | `root_cause` with evidence | live eval: evidence grounding | ⬜ |
| C6 | Propose/implement fix where permitted (2C) | `propose_code_patch`, `apply_patch_to_isolated_workspace`, policy capability check | deterministic | ⬜ |
| C7 | Run tests to validate (2C) | runner with isolation | deterministic: defect fails before, passes after | ⬜ |
| C8 | PR for human review (2C) | `create_github_pull_request` behind approval | deterministic: denied without approval | ⬜ |
| C9 | Escalate with full details (2C) | `escalate_issue` report | deterministic scenario 5 | ⬜ |
| C10 | No unauthorized production changes (2C) | policy gate, read-only DB, runner isolation | deterministic security tests | ⬜ |
| C11 | Ticket not default outcome (2C) | agent attempts investigation first; escalation only after attempts | live eval: escalation correctness | ⬜ |
| D1 | Understand business problem, users (2D) | PM prompt guidance, PRD sections | live eval: PRD completeness | ⬜ |
| D2 | Challenge proposed solution, explore alternatives (2D) | PRD `alternatives`, assumptions | live eval | ⬜ |
| D3 | Existing capabilities + dependencies (2D) | knowledge retrieval of product docs | live eval | ⬜ |
| D4 | Structured PRD with AC + metrics (2D) | `PrdContent` schema | deterministic schema test | ⬜ |
| D5 | Stakeholder approval (2D) | `prd_signoff` approval, PM/admin only | deterministic | ⬜ |
| D6 | Engineering tickets (2D) | tickets linked to approved version | deterministic | ⬜ |
| D7 | PRD evolves without losing agreed decisions (2D) | `prd_decisions` guard + conflicts | deterministic scenario 4 | ⬜ |
| E1 | Track ticket status (2E) | tickets, issue status | API tests | ⬜ |
| E2 | Blockers and dependencies (2E) | blocker detection service | deterministic | ⬜ |
| E3 | Follow up with stakeholders / request info (2E) | `followups` + worker sweep | deterministic | ⬜ |
| E4 | Track pending approvals (2E) | approval centre, follow-ups | API tests | ⬜ |
| E5 | Communicate progress to requester (2E) | notifications on status changes | deterministic | ⬜ |
| E6 | Validate solution with requester (2E) | `/validate` | deterministic | ⬜ |
| E7 | Reopen when unsuccessful (2E) | `/reopen`, `reopen_count` | deterministic | ⬜ |
| E8 | Auditable history (2E) | `audit_events` append-only | deterministic: update blocked | ⬜ |
| F1 | Previously resolved bugs (2F) | resolved issues → knowledge on close | deterministic | ⬜ |
| F2 | Product docs, historical PRDs (2F) | knowledge types | seed + retrieval test | ⬜ |
| F3 | Duplicate / recurring issues (2F) | vector similarity + `duplicate` classification | deterministic similarity + live | ⬜ |
| F4 | Org-specific business rules (2F) | `business_rule` docs, BR-CALL-001 | scenario 3 | ⬜ |
| F5 | Incorrect AI decisions + human feedback (2F) | `ai_feedback`, overrides → `decision_feedback` knowledge | deterministic | ⬜ |
| F6 | Conflicting / outdated information (2F) | provenance, `superseded`, rule_key conflict warning | deterministic | ⬜ |
| T1 | Context across conversations (3) | case file | restart test | ⬜ |
| T2 | Dynamic decisions (3) | model-chosen actions | unseen-input eval | ⬜ |
| T3 | Tool calling + autonomous execution (3) | graph + tools | deterministic + live | ⬜ |
| T4 | Persistent memory + workflow state (3) | Postgres + checkpoints + jobs | restart / recovery test | ⬜ |
| T5 | Human-in-the-loop (3) | approvals | deterministic | ⬜ |
| T6 | RBAC (3) | `rbac.py`, gate | deterministic | ⬜ |
| T7 | Observability + auditability (3) | logs, llm_calls, tool_executions, audit | API tests | ⬜ |
| T8 | Failure handling + recovery (3) | §5.5 of ARCHITECTURE | deterministic failure tests | ⬜ |
| T9 | AI evaluation (3) | `evals/` | eval run | ⬜ |
| T10 | Latency + cost awareness (3) | usage + cost tracking, budgets | deterministic | ⬜ |
| S1–S5 | Mandatory scenarios (4) | see IMPLEMENTATION_PLAN §1 | deterministic mechanics + live evals | ⬜ |
| DL1 | Deployable application (5) | Docker, render.yaml, vercel.json | smoke test | ⬜ |
| DL2 | Meaningful commit history (5) | phase commits | git log | ⬜ |
| DL3 | Architecture docs (5) | docs/ | — | ⬜ |
| DL4 | Sample app / sandbox (5) | `sandbox/collectionops` | its tests | ⬜ |
| DL5 | Eval framework + results (5) | `evals/` | results JSON | ⬜ |
| DL6 | Setup instructions (5) | README | — | ⬜ |
| DL7 | Demo video (5) | script in `docs/DEMO_SCRIPT.md`; recording is manual | — | ⬜ |
| DL8 | Known limitations (5) | `docs/KNOWN_LIMITATIONS.md` | — | ⬜ |
| DL9 | Decision log (6) | `docs/DECISION_LOG.md` | — | ⬜ |
