"""Run a dataset, aggregate scores, and apply the CI gate."""
from __future__ import annotations
from dataclasses import dataclass, field
from statistics import mean
from .dataset import EvalCase
from .generators import MockGenerator
from .metrics import score_case

@dataclass(frozen=True)
class EvalConfig:
    min_faithfulness: float=0.8
    min_relevance: float=0.3
    min_citation_coverage: float=0.5
    # Per-case floor: one fully hallucinated answer should fail CI even if
    # the mean looks fine.
    min_case_faithfulness: float=0.5
    # Any unsupported numeric claim fails the case: invented figures are
    # the highest-severity hallucination class this harness can detect.
    min_numeric_claim_accuracy: float=1.0

@dataclass
class CaseResult:
    id: str; question: str; answer: str; generated_by: str
    scores: dict; keyword_hits: list[str]; keyword_misses: list[str]
    @property
    def passed(self) -> bool:
        return not self.keyword_misses

@dataclass
class EvalReport:
    results: list[CaseResult]
    config: EvalConfig
    aggregates: dict=field(default_factory=dict)
    failures: list[str]=field(default_factory=list)
    @property
    def passed(self) -> bool:
        return not self.failures
    def to_dict(self) -> dict:
        return {"passed":self.passed,"aggregates":self.aggregates,
                "thresholds":vars(self.config),"failures":self.failures,
                "cases":[{"id":r.id,"question":r.question,"answer":r.answer,
                          "generated_by":r.generated_by,"scores":r.scores,
                          "keyword_hits":r.keyword_hits,"keyword_misses":r.keyword_misses}
                         for r in self.results]}

def run_dataset(cases: list[EvalCase], config: EvalConfig=EvalConfig(), generator=None) -> EvalReport:
    generator=generator or MockGenerator()
    results=[]
    for case in cases:
        if case.answer is not None:
            answer, by = case.answer, "dataset"
        else:
            answer, by = generator.generate(case), generator.name
        hits=[k for k in case.expected_keywords if k.lower() in answer.lower()]
        misses=[k for k in case.expected_keywords if k.lower() not in answer.lower()]
        results.append(CaseResult(case.id, case.question, answer, by,
                                  score_case(case.question, answer, list(case.sources)).to_dict(),
                                  hits, misses))
    agg={m: round(mean(r.scores[m] for r in results),4)
         for m in ("faithfulness","answer_relevance","citation_coverage",
                   "numeric_claim_accuracy")}
    agg["cases"]=len(results)
    failures=[]
    for metric, floor in (("faithfulness",config.min_faithfulness),
                          ("answer_relevance",config.min_relevance),
                          ("citation_coverage",config.min_citation_coverage)):
        if agg[metric] < floor:
            failures.append(f"mean {metric} {agg[metric]} < threshold {floor}")
    for r in results:
        if r.scores["faithfulness"] < config.min_case_faithfulness:
            failures.append(f"case {r.id}: faithfulness {r.scores['faithfulness']} "
                            f"< per-case floor {config.min_case_faithfulness}")
        if r.scores["numeric_claim_accuracy"] < config.min_numeric_claim_accuracy:
            bad=[c for c in r.scores["numeric_claims"] if not c["supported"]]
            failures.append(f"case {r.id}: unsupported numeric claims {bad}")
        if r.scores["invalid_citations"]:
            failures.append(f"case {r.id}: invalid citations {r.scores['invalid_citations']}")
        if r.keyword_misses:
            failures.append(f"case {r.id}: missing expected keywords {r.keyword_misses}")
    return EvalReport(results, config, agg, failures)
