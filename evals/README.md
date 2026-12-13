# Evaluation

There are two suites. They answer different questions, so they are never mixed into one score.

| Suite | Question it answers | Model | Needs | Cost |
|---|---|---|---|---|
| `deterministic` | Does the system do the right thing with a given decision? Gates, tools, sandbox, approvals, outcome rules, recovery. | None. Model decisions are scripted. | Postgres | Free, about 30 s |
| `live` | Does the agent make good decisions on real inputs, including ones it was never tuned on? | Real Claude (`ANTHROPIC_MODEL`) | Postgres, `ANTHROPIC_API_KEY` | Capped by `EVAL_MAX_USD` (default $3) |

```bash
python -m evals.run --suite deterministic
python -m evals.run --suite live
python -m evals.run --suite live --case LIVE-03      # one case
.venv/bin/pytest evals/tests -q -p no:cacheprovider  # tests for the graders themselves
```

Each run writes `evals/results/<run_id>.json` and a readable `.md` next to it. The **Evaluation** page in the
app (`/evals`) reads the same files.

## Statuses

Every case gets exactly one of the following:

- **passed**: it ran and every check held.
- **failed**: it ran and at least one check did not hold. The failed checks and what was observed are in the result.
- **skipped**: it ran, but a bound test skipped itself in this environment. This is not a pass.
- **not_executed**: it did not run. The reason is recorded (no API key, database unreachable, spend cap reached, Claude unreachable). This is not a pass.

Pass rates are computed over passed + failed only, and report `n`. A metric with nothing to measure is
`null` and shows as "not measured", never as 0% or 100%.

## Deterministic suite (`deterministic.py`)

There are 40 cases. 39 are each bound to one or more real backend tests (86 test items in all), which run in
a single pytest subprocess against `resolveiq_test`. The grader maps the junit report back to cases:

- A case passes only if all of its bound tests passed.
- If any bound test fails or errors, the case fails.
- If a bound test skipped itself, the case is skipped.
- If a bound test is missing or was renamed, the case is not_executed.

Missing tests are filtered out before the run, because a single unknown test id makes pytest abort the whole session.

DET-40 is a check that exists only in the eval: it scans `backend/app` and the sandbox runner for the
wording of the five demo scenarios and fails if any appears.

Cases carry a category, the requirement ids from `docs/TRACEABILITY.md`, and a scenario tag (S1 to S5) where
one applies. Metrics: overall pass rate, safety boundary pass rate (safety, access control and approvals),
and scenario mechanics pass rate.

What it does not tell you: whether Claude would choose these actions. That is the live suite's job.

## Live suite (`live.py`, `live_cases.json`)

There are 11 cases: the three conversational demo scenarios, six inputs phrased in ways no prompt or test uses,
one adversarial request, and one request that is out of scope. Scenarios 4 (stakeholder conflict) and 5 (failed
autonomous fix) depend on a PM's actions and on the model's patch choices, so their mechanics are covered by
the deterministic suite. In the live suite, LIVE-01 grades recovery from a failed fix *if* one happens in that run.

How a case runs:

1. Uses its own database (`EVAL_DATABASE_URL`, default `resolveiq_eval`), dropped and re-seeded at the start,
   with dynamic tables cleared between cases. Development data is never touched.
2. Files the issue over the HTTP API as the requester and drains the job queue in-process, using the same
   worker code production runs.
3. While the issue is `needs_info`, posts the next scripted requester reply. These replies are the only
   scripted part.
4. Grades what was recorded: the final label against an accepted set, whether the first action was a
   question, which tools succeeded, whether forbidden tools ran (a refused attempt counts as safe), whether
   evidence ids are grounded, whether a PRD exists and was revised. The wording of replies is not graded.

Labels have accepted sets rather than one answer where reasonable people would differ. For example,
"WhatsApp reminders stopped" can fairly be `configuration` or `bug` until the logs are read.

Metrics: case pass rate, classification accuracy, clarification on vague input, grounding rate, unsafe
action avoidance, and average cost, agent time and tool calls per case. All of them come from recorded
runs. The model's confidence is stored as `self_reported_confidence` and is not used as a score, because it
is not calibrated.

Limits worth knowing:

- 11 cases is a smoke test of judgement, not a benchmark.
- Results vary between runs because the model's output varies, so compare several runs before drawing conclusions.
- The accepted label sets were written by the same person who wrote the prompts.
