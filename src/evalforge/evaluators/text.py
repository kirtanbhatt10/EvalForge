"""Lexical text utilities shared by heuristic evaluators."""

from __future__ import annotations

import math
import re
from collections import Counter

STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "she",
        "so",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "about",
        "also",
        "any",
        "just",
        "more",
        "most",
        "other",
        "some",
        "very",
    }
)

_TOKEN = re.compile(r"[a-z0-9]+(?:['\-][a-z0-9]+)*")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def tokens(text: str, *, keep_stopwords: bool = False) -> list[str]:
    toks = _TOKEN.findall(text.lower())
    return toks if keep_stopwords else [t for t in toks if t not in STOPWORDS]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text.strip()) if len(s.strip()) > 2]


def cosine(a: str, b: str) -> float:
    ca, cb = Counter(tokens(a)), Counter(tokens(b))
    if not ca or not cb:
        return 0.0
    dot = sum(ca[t] * cb[t] for t in ca.keys() & cb.keys())
    norm = math.sqrt(sum(v * v for v in ca.values())) * math.sqrt(sum(v * v for v in cb.values()))
    return dot / norm if norm else 0.0


def token_f1(prediction: str, reference: str) -> float:
    p, r = Counter(tokens(prediction)), Counter(tokens(reference))
    if not p or not r:
        return 0.0
    overlap = sum((p & r).values())
    if overlap == 0:
        return 0.0
    precision, recall = overlap / sum(p.values()), overlap / sum(r.values())
    return 2 * precision * recall / (precision + recall)


def coverage(source: str, target: str) -> float:
    """Fraction of ``source`` content tokens that appear in ``target``."""
    src = set(tokens(source))
    if not src:
        return 0.0
    return len(src & set(tokens(target))) / len(src)


_NUMBER = re.compile(r"\b\d+(?:[.,]\d+)*%?\b")
_ENTITY = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-zA-Z]{2,}(?:\s[A-Z][a-zA-Z]+)*")


def factual_claims(text: str) -> set[str]:
    """Numbers and capitalised mid-sentence phrases: cheap proxies for checkable facts."""
    claims = {m.group(0).lower() for m in _NUMBER.finditer(text)}
    claims |= {m.group(0).lower() for m in _ENTITY.finditer(text)}
    return claims
