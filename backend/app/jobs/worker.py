"""Durable job worker on Postgres.

Claiming uses FOR UPDATE SKIP LOCKED, so several workers (or instances) never take
the same job. A job whose lease expired (worker crashed mid-run) is claimable
again, which is how interrupted agent runs recover (DECISION_LOG D3, D9).
"""
import logging
import os
import socket
import threading
import traceback
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import session_scope
from app.models import Job
from app.services import followups

log = logging.getLogger("resolveiq.worker")
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"

HANDLERS: dict[str, Callable[[dict, Job], None]] = {}


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def _load_handlers() -> None:
    # Import modules that register handlers. Kept lazy to avoid import cycles at app start.
    import app.agent.runner  # noqa: F401
    import app.agent.prd  # noqa: F401


def claim_one(db: Session) -> Job | None:
    now = datetime.now(UTC)
    job = db.scalar(
        select(Job).where(or_(
            (Job.status == "queued") & (Job.run_at <= now),
            (Job.status == "running") & (Job.locked_until < now),  # abandoned by a dead worker
        )).order_by(Job.run_at).limit(1).with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status, job.locked_by = "running", WORKER_ID
    job.locked_until = now + timedelta(seconds=get_settings().job_lease_s)
    job.attempts += 1
    job.updated_at = now
    return job


def execute(job_id, kind: str, payload: dict) -> None:
    fn = HANDLERS.get(kind)
    status, error = "succeeded", None
    try:
        if fn is None:
            raise RuntimeError(f"No handler registered for job kind {kind!r}")
        with session_scope() as db:
            job = db.get(Job, job_id)
        fn(payload, job)
    except Exception as exc:  # recorded on the job row and logged, never swallowed
        status, error = "failed", f"{exc.__class__.__name__}: {exc}\n{traceback.format_exc(limit=5)}"
        log.exception("job_failed", extra={"job_id": str(job_id), "kind": kind})
    with session_scope() as db:
        job = db.get(Job, job_id, with_for_update=True)
        job.updated_at = datetime.now(UTC)
        job.locked_by = job.locked_until = None
        if status == "succeeded":
            job.status, job.last_error = "succeeded", None
        elif job.attempts >= job.max_attempts:
            job.status, job.last_error = "dead", error
            _on_dead(db, job)
        else:
            job.status, job.last_error = "queued", error
            job.run_at = datetime.now(UTC) + timedelta(seconds=10 * 2 ** (job.attempts - 1))


def _on_dead(db: Session, job: Job) -> None:
    hook = DEAD_HOOKS.get(job.kind)
    if hook:
        hook(db, job)


DEAD_HOOKS: dict[str, Callable[[Session, Job], None]] = {}


def run_pending(max_jobs: int = 10) -> dict:
    """Process up to max_jobs due jobs and sweep follow-ups. Used by the loop, the cron hook and tests."""
    _load_handlers()
    processed = 0
    for _ in range(max_jobs):
        with session_scope() as db:
            job = claim_one(db)
            claimed = (job.id, job.kind, dict(job.payload)) if job else None
        if claimed is None:
            break
        execute(*claimed)
        processed += 1
    with session_scope() as db:
        sent = followups.sweep_due(db)
    return {"jobs_processed": processed, "followups_sent": sent}


def run_forever(stop: threading.Event) -> None:
    interval = get_settings().worker_poll_interval_s
    log.info("worker_started", extra={"worker_id": WORKER_ID})
    while not stop.is_set():
        try:
            result = run_pending(max_jobs=5)
            if result["jobs_processed"]:
                continue  # drain quickly when busy
        except Exception:
            log.exception("worker_loop_error")
        stop.wait(interval)


def stats(db: Session) -> dict:
    rows = db.execute(text("SELECT status, count(*) FROM jobs GROUP BY status")).all()
    return {r[0]: r[1] for r in rows}
