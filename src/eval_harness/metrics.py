"""Deterministic, explainable scoring metrics.

These are lexical proxies, not an LLM judge: they are cheap, reproducible in
CI, and every score can be traced to specific sentences/tokens. The README
explains where an LLM-as-judge would slot in for production.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, asdict
from .text import tokens, sentences, tf_cosine, containment

_CITATION=re.compile(r"\[(\d+)\]")
_NUMBER=re.compile(r"\d+(?:\.\d+)?")

@dataclass(frozen=True)
class CaseScore:
    faithfulness: float
    answer_relevance: float
    citation_coverage: float
    unsupported_sentences: tuple[str, ...]
    invalid_citations: tuple[int, ...]
    def to_dict(self) -> dict:
        d=asdict(self); d["unsupported_sentences"]=list(self.unsupported_sentences)
        d["invalid_citations"]=list(self.invalid_citations); return d

def _sentence_supported(sentence: str, context: str, threshold: float) -> bool:
    """A sentence is supported if most content tokens appear in context AND
    every number it states appears verbatim in context (numbers are where
    hallucination hurts most and lexical overlap alone would miss a swap)."""
    clean=_CITATION.sub("", sentence)
    if not tokens(clean):
        return True
    ctx_numbers=set(_NUMBER.findall(context))
    if any(n not in ctx_numbers for n in _NUMBER.findall(clean)):
        return False
    return containment(clean, context) >= threshold

def faithfulness(answer: str, context: str, *, support_threshold: float=0.6) -> tuple[float, tuple[str, ...]]:
    """Fraction of answer sentences supported by the retrieved context."""
    sents=sentences(answer)
    if not sents:
        return 0.0, ()
    unsupported=tuple(s for s in sents if not _sentence_supported(s, context, support_threshold))
    return (len(sents)-len(unsupported))/len(sents), unsupported

def answer_relevance(answer: str, question: str) -> float:
    """TF-cosine between question and answer, scaled so on-topic answers
    that add detail are not punished as harshly as raw cosine would.
    Returns 0 for an empty answer; capped at 1."""
    if not answer.strip() or not question.strip():
        return 0.0
    raw=tf_cosine(question, answer)
    # Question-token recall matters more than symmetric similarity here:
    # a good answer covers the question's terms and then some.
    recall=containment(question, answer)
    return min(1.0, 0.5*raw + 0.5*recall)

def citation_coverage(answer: str, num_sources: int) -> tuple[float, tuple[int, ...]]:
    """Fraction of answer sentences carrying at least one valid [n] citation,
    plus any citation indices that point outside 1..num_sources."""
    sents=sentences(answer)
    if not sents:
        return 0.0, ()
    cited=0; invalid=[]
    for s in sents:
        idx=[int(i) for i in _CITATION.findall(s)]
        valid=[i for i in idx if 1 <= i <= num_sources]
        invalid.extend(i for i in idx if i not in valid)
        if valid:
            cited+=1
    return cited/len(sents), tuple(sorted(set(invalid)))

def score_case(question: str, answer: str, sources: list[str]) -> CaseScore:
    """Score one (question, answer, retrieved sources) triple."""
    context="\n".join(sources)
    faith, unsupported=faithfulness(answer, context)
    coverage, invalid=citation_coverage(answer, len(sources))
    return CaseScore(round(faith,4), round(answer_relevance(answer, question),4),
                     round(coverage,4), unsupported, invalid)
