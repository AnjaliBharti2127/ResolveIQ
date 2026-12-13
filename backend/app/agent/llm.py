"""Claude access for the agent: one call = one recorded llm_calls row.

Design notes (DECISION_LOG D15, D22):
- Opus 5.5 rejects forced tool_choice, so tools use tool_choice=auto with strict schemas, and the
  final answer is constrained by output_config.format (JSON schema).
- Thinking stays on (it cannot be disabled on this model); its content is never stored or shown.
- Refusals fall back server-side when enabled; a refusal that survives is surfaced as an error.
- A per-organisation daily spend cap is checked before every call.
"""
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from sqlalchemy import func, select

from app.config import Settings, get_settings
from app.db import session_scope
from app.models import LlmCall

log = logging.getLogger("resolveiq.llm")

# USD per million tokens: (input, output, cache_read, cache_write). Unknown models are priced as the
# configured default and flagged in the log, never silently as zero.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-opus-5": (5.0, 25.0, 0.50, 6.25),
    "claude-opus-4-8": (5.0, 25.0, 0.50, 6.25),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5),
    "claude-sonnet-5": (2.0, 10.0, 0.20, 2.5),
    "scripted": (0.0, 0.0, 0.0, 0.0),  # ScriptedLLM in tests/deterministic evals: tokens counted, nothing billed
}


class LLMError(Exception):
    """The model call failed in a way the run cannot recover from (config, budget, API, refusal)."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass
class LLMResponse:
    content: list[dict]            # assistant content blocks, ready to append to the conversation
    stop_reason: str
    model: str
    usage: Usage = field(default_factory=Usage)


class LLM(Protocol):
    def create(self, *, system: str, messages: list[dict], tools: list[dict], output_schema: dict | None,
               max_tokens: int, model: str | None = None) -> LLMResponse: ...


def cost_usd(model: str, u: Usage, default_model: str) -> Decimal:
    if not (u.input_tokens or u.output_tokens or u.cache_read_tokens or u.cache_write_tokens):
        return Decimal(0)
    price = PRICES.get(model)
    if price is None:
        log.warning("unknown_model_price", extra={"model": model})
        price = PRICES.get(default_model, PRICES["claude-opus-5-5"])
    pin, pout, pread, pwrite = price
    total = (u.input_tokens * pin + u.output_tokens * pout + u.cache_read_tokens * pread
             + u.cache_write_tokens * pwrite) / 1_000_000
    return Decimal(str(round(total, 6)))


def _echo_blocks(blocks: list[dict]) -> list[dict]:
    """Prepare a response's content for the next request in the same conversation.

    After a mid-output refusal fallback, thinking and tool_use blocks before the last `fallback`
    block must not be echoed; the fallback block itself stays where it was.
    """
    last_fb = max((i for i, b in enumerate(blocks) if b.get("type") == "fallback"), default=-1)
    if last_fb < 0:
        return blocks
    drop = {"thinking", "redacted_thinking", "tool_use"}
    return [b for i, b in enumerate(blocks) if i >= last_fb or b.get("type") not in drop]


class AnthropicLLM:
    def __init__(self, settings: Settings):
        if not settings.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY is not configured, so the agent cannot run in this environment.")
        import anthropic
        self.settings = settings
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=settings.anthropic_timeout_s,
                                          max_retries=settings.anthropic_max_retries)

    def create(self, *, system, messages, tools, output_schema, max_tokens, model=None) -> LLMResponse:
        import anthropic
        s = self.settings
        output_config: dict = {"effort": s.anthropic_effort}
        if output_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": output_schema}
        kwargs = dict(model=model or s.anthropic_model, max_tokens=max_tokens, system=system, messages=messages,
                      output_config=output_config, cache_control={"type": "ephemeral"})
        if tools:
            kwargs.update(tools=tools, tool_choice={"type": "auto"})
        if s.anthropic_refusal_fallback:
            kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        try:
            resp = self.client.beta.messages.create(**kwargs)
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Claude API returned {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:  # includes timeouts, after the SDK's own retries
            raise LLMError(f"Could not reach the Claude API: {exc.__class__.__name__}") from exc
        u = resp.usage
        usage = Usage(u.input_tokens or 0, u.output_tokens or 0, u.cache_read_input_tokens or 0,
                      u.cache_creation_input_tokens or 0)
        blocks = [b.model_dump(mode="json", by_alias=True, exclude_none=True) for b in resp.content]
        return LLMResponse(_echo_blocks(blocks), resp.stop_reason or "end_turn", resp.model, usage)


class ScriptedLLM:
    """Deterministic stand-in for tests and the deterministic eval suite. Never used in production.

    `script` is a list of steps. A step is either an LLMResponse, or a callable that receives the
    conversation so far and returns one, so a scripted run can react to real tool results.
    """

    def __init__(self, script: list, model: str = "scripted"):
        self.script, self.model, self.calls = list(script), model, []

    def create(self, *, system, messages, tools, output_schema, max_tokens, model=None) -> LLMResponse:
        self.calls.append({"system": system, "messages": [dict(m) for m in messages],
                           "tools": [t["name"] for t in tools], "requested_model": model, "max_tokens": max_tokens})
        if not self.script:
            raise LLMError("ScriptedLLM ran out of scripted responses")
        step = self.script.pop(0)
        resp = step(messages) if callable(step) else step
        if isinstance(resp, Exception):
            raise resp
        return resp


_factory: Callable[[Settings], LLM] | None = None


def set_llm_factory(factory: Callable[[Settings], LLM] | None) -> None:
    """Tests and the eval runner swap in a scripted model here."""
    global _factory
    _factory = factory


def get_llm(settings: Settings | None = None) -> LLM:
    settings = settings or get_settings()
    return _factory(settings) if _factory else AnthropicLLM(settings)


def spent_today(db, org_id) -> Decimal:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.coalesce(func.sum(LlmCall.cost_usd), 0)).where(
        LlmCall.org_id == org_id, LlmCall.created_at >= start)) or Decimal(0)


def call(llm: LLM, *, org_id, issue_id, run_id, purpose: str, system: str, messages: list[dict], tools: list[dict],
         output_schema: dict | None, max_tokens: int = 16000, model: str | None = None) -> LLMResponse:
    """Budget check, model call, and an llm_calls row whatever happens."""
    settings = get_settings()
    with session_scope() as db:
        spent = spent_today(db, org_id)
    if spent >= Decimal(str(settings.org_daily_llm_budget_usd)):
        raise LLMError(f"Daily model budget for this organisation (${settings.org_daily_llm_budget_usd:.2f}) is "
                       "used up. The agent will be available again tomorrow, or an admin can raise the limit.")
    started = time.perf_counter()
    error, resp = None, None
    try:
        resp = llm.create(system=system, messages=messages, tools=tools, output_schema=output_schema,
                          max_tokens=max_tokens, model=model)
        if resp.stop_reason == "refusal":
            error = "The model declined this request (refusal) and no fallback model completed it."
    except LLMError as exc:
        error = str(exc)
    latency = int((time.perf_counter() - started) * 1000)
    model = resp.model if resp else (model or settings.anthropic_model)
    usage = resp.usage if resp else Usage()
    with session_scope() as db:
        db.add(LlmCall(org_id=org_id, run_id=run_id, issue_id=issue_id, purpose=purpose, model=model,
                       input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                       cache_read_tokens=usage.cache_read_tokens, cache_write_tokens=usage.cache_write_tokens,
                       cost_usd=cost_usd(model, usage, settings.anthropic_model), latency_ms=latency,
                       stop_reason=resp.stop_reason if resp else None, error=error))
    log.info("llm_call", extra={"purpose": purpose, "model": model, "latency_ms": latency,
                                "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                                "error": error})
    if error:
        raise LLMError(error)
    return resp
