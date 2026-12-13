"""Is cited evidence related to the claim it is cited for? (D32)

Existence is checked elsewhere (an id must name recorded evidence). This adds a relevance check: the
claim and the evidence's underlying content (tool input and output, knowledge document, or message)
are embedded with the same embedder as retrieval, and a ref whose cosine falls below RELEVANCE_FLOOR is
reported as weakly related. It is lexical-plus-concept similarity, not entailment, so it only warns.
"""
import json
import uuid

from sqlalchemy import select

from app.embeddings import cosine, embed
from app.models import Evidence, KnowledgeDocument, Message, ToolExecution

# Calibrated on the CollectionOps corpus: unrelated claim/evidence pairs scored <= 0.13, related >= 0.24.
RELEVANCE_FLOOR = 0.15
_MAX_CHARS = 6000


def evidence_text(db, ev: Evidence) -> str:
    parts = [ev.summary]
    if ev.tool_execution_id:
        te = db.get(ToolExecution, ev.tool_execution_id)
        if te is not None:
            parts.append(json.dumps(te.input, default=str))
            parts.append(json.dumps(te.output, default=str)[:_MAX_CHARS])
    if ev.knowledge_id:
        doc = db.get(KnowledgeDocument, ev.knowledge_id)
        if doc is not None:
            parts += [doc.title, doc.content[:_MAX_CHARS]]
    if ev.message_id:
        msg = db.get(Message, ev.message_id)
        if msg is not None:
            parts.append(msg.content[:_MAX_CHARS])
    return "\n".join(parts)


def relevance(db, issue_id: uuid.UUID, claim: str, refs: list[str]) -> dict[str, float]:
    """Cosine between the claim and each cited ref that exists; empty when the claim has no content."""
    claim_vec = embed(claim or "")
    if claim_vec is None or not refs:
        return {}
    seqs = {int(r[1:]) for r in refs if r[:1] == "E" and r[1:].isdigit()}
    rows = db.scalars(select(Evidence).where(Evidence.issue_id == issue_id, Evidence.seq.in_(seqs))).all()
    scores = {}
    for ev in rows:
        vec = embed(evidence_text(db, ev))
        scores[ev.ref] = round(cosine(claim_vec, vec), 3) if vec else 0.0
    return scores


def weakly_related(db, issue_id: uuid.UUID, claim: str, refs: list[str]) -> list[str]:
    scores = relevance(db, issue_id, claim, refs)
    return [r for r in refs if r in scores and scores[r] < RELEVANCE_FLOOR]
