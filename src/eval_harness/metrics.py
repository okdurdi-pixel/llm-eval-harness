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
class NumericClaim:
    """One number stated in an answer, with its unit word if present."""
    value: str            # as written, e.g. "99.9"
    unit: str | None      # following word, e.g. "percent" / "days"
    supported: bool
    reason: str           # "ok" | "number not in sources" | "unit mismatch"
    def to_dict(self) -> dict:
        return asdict(self)

@dataclass(frozen=True)
class CaseScore:
    faithfulness: float
    answer_relevance: float
    citation_coverage: float
    unsupported_sentences: tuple[str, ...]
    invalid_citations: tuple[int, ...]
    numeric_claim_accuracy: float = 1.0
    numeric_claims: tuple[NumericClaim, ...] = ()
    def to_dict(self) -> dict:
        d=asdict(self); d["unsupported_sentences"]=list(self.unsupported_sentences)
        d["invalid_citations"]=list(self.invalid_citations)
        d["numeric_claims"]=[c.to_dict() for c in self.numeric_claims]
        return d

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
    claims=numeric_claims(answer, context)
    accuracy=(sum(c.supported for c in claims)/len(claims)) if claims else 1.0
    return CaseScore(round(faith,4), round(answer_relevance(answer, question),4),
                     round(coverage,4), unsupported, invalid,
                     round(accuracy,4), claims)


_CLAIM=re.compile(r"(\d+(?:\.\d+)?)\s*([a-zA-Z%]+)?")
# Words that follow a number without being its unit.
_NON_UNITS=frozenset("the a an and or of to in is are was were for with on at by from".split())

def numeric_claims(answer: str, context: str) -> tuple[NumericClaim, ...]:
    """Check every number the answer states, with its unit, against sources.

    Faithfulness already rejects a sentence whose number is absent from
    the sources. This checker is stricter and more specific: it pairs each
    number with the word after it, so "30 business days" against a source
    saying "30 calendar days" is a unit mismatch even though 30 appears
    verbatim, and it reports *which* claim failed instead of only naming
    the sentence. Citations like [1] are not claims and are stripped.
    """
    clean=_CITATION.sub("", answer)
    ctx=context.lower()
    ctx_numbers=set(_NUMBER.findall(context))
    claims=[]
    for value, unit in _CLAIM.findall(clean):
        unit=unit.lower() if unit and unit.lower() not in _NON_UNITS else None
        if value not in ctx_numbers:
            claims.append(NumericClaim(value, unit, False,
                                       "number not in sources"))
        elif unit and not re.search(
                r"\b"+re.escape(value)+r"\s*"+re.escape(unit)+r"\b", ctx):
            claims.append(NumericClaim(value, unit, False, "unit mismatch"))
        else:
            claims.append(NumericClaim(value, unit, True, "ok"))
    return tuple(claims)

def numeric_claim_accuracy(answer: str, context: str) -> float:
    """Fraction of numeric claims supported; 1.0 when none are made
    (an answer that states no numbers cannot get one wrong)."""
    claims=numeric_claims(answer, context)
    if not claims:
        return 1.0
    return sum(c.supported for c in claims)/len(claims)
