"""Dataset-driven LLM evaluation harness (stdlib-only core)."""
from .metrics import (faithfulness, answer_relevance, citation_coverage,
                      numeric_claim_accuracy, numeric_claims, score_case)
from .history import RunHistory, dataset_hash
from .runner import run_dataset, EvalConfig
__all__=["faithfulness","answer_relevance","citation_coverage","score_case",
         "numeric_claims","numeric_claim_accuracy","run_dataset",
         "EvalConfig","RunHistory","dataset_hash"]
__version__="1.1.0"
