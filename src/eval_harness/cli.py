"""CLI: `python -m eval_harness.cli run data/sample.jsonl --out reports/`
Exit code 0 = gate passed, 1 = gate failed (CI-friendly), 2 = bad input."""
from __future__ import annotations
import argparse, sys
from pathlib import Path
from .dataset import load_dataset, DatasetError
from .generators import MockGenerator, OpenAICompatibleGenerator
from .report import to_json, to_markdown
from .runner import EvalConfig, run_dataset

def main(argv: list[str] | None=None) -> int:
    p=argparse.ArgumentParser(prog="llm-eval", description="Dataset-driven LLM regression gate")
    sub=p.add_subparsers(dest="cmd", required=True)
    run=sub.add_parser("run"); run.add_argument("dataset")
    run.add_argument("--out", default=None, help="directory for report.json/report.md")
    run.add_argument("--generator", choices=["mock","openai"], default="mock")
    run.add_argument("--min-faithfulness", type=float, default=0.8)
    run.add_argument("--min-relevance", type=float, default=0.3)
    run.add_argument("--min-citation-coverage", type=float, default=0.5)
    args=p.parse_args(argv)
    try:
        cases=load_dataset(args.dataset)
    except (DatasetError, OSError) as e:
        print(f"error: {e}", file=sys.stderr); return 2
    if args.generator=="openai":
        gen=OpenAICompatibleGenerator.from_env()
        if gen is None:
            print("error: OPENAI_API_KEY not set", file=sys.stderr); return 2
    else:
        gen=MockGenerator()
    cfg=EvalConfig(args.min_faithfulness, args.min_relevance, args.min_citation_coverage)
    report=run_dataset(cases, cfg, gen)
    print(to_markdown(report))
    if args.out:
        out=Path(args.out); out.mkdir(parents=True, exist_ok=True)
        (out/"report.json").write_text(to_json(report), encoding="utf-8")
        (out/"report.md").write_text(to_markdown(report), encoding="utf-8")
        print(f"wrote {out/'report.json'} and {out/'report.md'}")
    return 0 if report.passed else 1

if __name__=="__main__":
    raise SystemExit(main())
