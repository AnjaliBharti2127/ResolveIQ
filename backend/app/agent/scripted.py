"""Builders for scripted model responses (deterministic tests and the deterministic eval suite).

These produce the same block shapes the Anthropic API returns, so the graph code path is identical.
"""
import itertools
import json

from app.agent.llm import LLMResponse, ScriptedLLM, Usage

_ids = itertools.count(1)


def tool_call(name: str, input: dict, *more: tuple[str, dict]) -> LLMResponse:
    calls = [(name, input), *more]
    blocks = [{"type": "tool_use", "id": f"toolu_{next(_ids):06d}", "name": n, "input": i} for n, i in calls]
    return LLMResponse(blocks, "tool_use", "scripted", Usage(1000, 100))


def outcome(**fields) -> dict:
    base = {"message_to_user": "", "understanding": "", "new_facts": [], "answered_question_ids": [],
            "dropped_question_ids": [], "new_questions": [], "assumptions": [], "classification": None,
            "root_cause": None, "next_action": "ask_user", "decision_summary": ""}
    unknown = set(fields) - set(base)
    if unknown:
        raise KeyError(f"unknown outcome fields: {unknown}")
    return {**base, **fields}


def final(**fields) -> LLMResponse:
    return LLMResponse([{"type": "text", "text": json.dumps(outcome(**fields))}], "end_turn", "scripted",
                       Usage(1500, 300))


def raw_text(text: str) -> LLMResponse:
    return LLMResponse([{"type": "text", "text": text}], "end_turn", "scripted", Usage(1000, 50))


def classification(label: str, rationale: str = "", evidence_ids=(), confidence: str = "medium",
                   change_reason: str | None = None, duplicate_of: str | None = None) -> dict:
    return {"label": label, "rationale": rationale or f"Classified as {label}", "evidence_ids": list(evidence_ids),
            "self_reported_confidence": confidence, "change_reason": change_reason,
            "duplicate_of_issue_key": duplicate_of}


def last_tool_results(messages: list[dict]) -> list[dict]:
    """Parsed tool_result payloads from the most recent user turn (what the model just saw)."""
    content = messages[-1]["content"]
    if isinstance(content, str):
        return []
    return [json.loads(b["content"]) for b in content if b.get("type") == "tool_result"]


__all__ = ["ScriptedLLM", "tool_call", "final", "raw_text", "outcome", "classification", "last_tool_results"]
