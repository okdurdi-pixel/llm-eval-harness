"""Dataset-driven LLM evaluation harness (stdlib-only core)."""
from .metrics import faithfulness, answer_relevance, citation_coverage, score_case
from .runner import run_dataset, EvalConfig
__all__=["faithfulness","answer_relevance","citation_coverage","score_case","run_dataset","EvalConfig"]
__version__="0.1.0"
