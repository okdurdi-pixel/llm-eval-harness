"""Text utilities shared by the metrics: tokenisation and TF cosine."""
from __future__ import annotations
import math, re
from collections import Counter

STOPWORDS=frozenset("a an the is are was were be been being of to in on for and or with as at by from it its this that these those i you he she we they".split())
_TOKEN=re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_SENT=re.compile(r".*?(?:(?<!\d)[.!?](?!\d)|$)")

def tokens(text: str, *, drop_stopwords: bool=True) -> list[str]:
    """Lowercase alphanumeric tokens, optionally without stopwords."""
    out=_TOKEN.findall(text.lower())
    return [t for t in out if t not in STOPWORDS] if drop_stopwords else out

def sentences(text: str) -> list[str]:
    """Split into sentences; a fragment without punctuation is one sentence."""
    parts=[s.strip() for s in _SENT.findall(text) if s.strip()]
    return parts or ([text.strip()] if text.strip() else [])

def tf_cosine(a: str, b: str) -> float:
    """Cosine similarity between term-frequency vectors of two texts."""
    ca, cb = Counter(tokens(a)), Counter(tokens(b))
    if not ca or not cb:
        return 0.0
    dot=sum(ca[t]*cb[t] for t in ca.keys() & cb.keys())
    na=math.sqrt(sum(v*v for v in ca.values())); nb=math.sqrt(sum(v*v for v in cb.values()))
    return dot/(na*nb) if na and nb else 0.0

def containment(needle: str, haystack: str) -> float:
    """Fraction of needle's distinct content tokens present in haystack."""
    n=set(tokens(needle)); h=set(tokens(haystack))
    return len(n & h)/len(n) if n else 0.0
