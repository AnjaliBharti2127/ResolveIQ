"""Local feature-hashing embedder (DECISION_LOG D8).

Lexical, not semantic: texts that share words and word pairs end up close.
Deterministic and free, which makes duplicate detection testable offline.
"""
import hashlib
import math
import re

from app.models import EMBED_DIM

_STOP = set("""a an the and or but if then of to in on at for from by with without is are was were be been
being it its this that these those we our you your they their i me my he she his her them as not no do does
did can could should would will just than so very please also into about over after before up down out""".split())
_WORD = re.compile(r"[a-z0-9]+")
_SUFFIXES = ("ations", "ation", "ings", "ing", "edly", "ed", "ies", "es", "ly", "s")


def _stem(word: str) -> str:
    for suf in _SUFFIXES:
        if len(word) > len(suf) + 2 and word.endswith(suf):
            return word[: -len(suf)]
    return word


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in _WORD.findall(text.lower()) if w not in _STOP]


def _bucket(feature: str) -> tuple[int, float]:
    h = hashlib.blake2b(feature.encode(), digest_size=8).digest()
    n = int.from_bytes(h, "big")
    return n % EMBED_DIM, (1.0 if (n >> 63) & 1 else -1.0)


def embed(text: str) -> list[float] | None:
    toks = tokens(text)
    if not toks:
        return None
    vec = [0.0] * EMBED_DIM
    features = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    for f in features:
        idx, sign = _bucket(f)
        vec[idx] += sign * (0.5 if "_" in f else 1.0)
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return None
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
