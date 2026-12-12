"""Agent job handler. Replaced by the real implementation in phase 3."""
from app.jobs.worker import handler


@handler("agent_run")
def run_agent_job(payload: dict, job) -> None:
    raise NotImplementedError("The agent is not implemented yet (phase 3)")
