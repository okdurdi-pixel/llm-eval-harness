"""CLI: run the gate, inspect run history, diff two runs.

    python -m eval_harness.cli run data/sample.jsonl --out reports/ \
        --history runs.db --label "$GIT_SHA"
    python -m eval_harness.cli history --history runs.db
    python -m eval_harness.cli diff 3 4 --history runs.db

Exit codes for `run`: 0 = gate passed, 1 = gate failed (CI-friendly),
2 = bad input. `diff` exits 1 when the later run regressed (a case lost
more than the tolerance of faithfulness, or pass became fail), else 0,
so it can gate a deploy the same way `run` gates a merge.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .dataset import load_dataset, DatasetError
from .generators import MockGenerator, OpenAICompatibleGenerator
from .history import RunHistory, dataset_hash
from .report import to_html, to_json, to_markdown
from .runner import EvalConfig, run_dataset


def _cmd_run(args) -> int:
    try:
        cases = load_dataset(args.dataset)
    except (DatasetError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.generator == "openai":
        gen = OpenAICompatibleGenerator.from_env()
        if gen is None:
            print("error: OPENAI_API_KEY not set", file=sys.stderr)
            return 2
    else:
        gen = MockGenerator()
    cfg = EvalConfig(args.min_faithfulness, args.min_relevance,
                     args.min_citation_coverage)
    report = run_dataset(cases, cfg, gen)
    print(to_markdown(report))
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.json").write_text(to_json(report), encoding="utf-8")
        (out / "report.md").write_text(to_markdown(report), encoding="utf-8")
        (out / "report.html").write_text(to_html(report), encoding="utf-8")
        print(f"wrote {out/'report.json'}, {out/'report.md'} "
              f"and {out/'report.html'}")
    if args.history:
        history = RunHistory(args.history)
        run_id = history.record(report, label=args.label or "run",
                                dataset_sha256=dataset_hash(cases))
        history.close()
        print(f"recorded run #{run_id} in {args.history}")
    return 0 if report.passed else 1


def _cmd_history(args) -> int:
    history = RunHistory(args.history)
    runs = history.list_runs(limit=args.limit)
    history.close()
    if not runs:
        print("no runs recorded")
        return 0
    print(f"{'id':>4}  {'result':<6}  {'faith':>6}  {'relev':>6}  label")
    for r in runs:
        a = r["aggregates"]
        print(f"{r['id']:>4}  {'PASS' if r['passed'] else 'FAIL':<6}  "
              f"{a.get('faithfulness', 0):>6}  "
              f"{a.get('answer_relevance', 0):>6}  {r['label']}")
    return 0


def _cmd_diff(args) -> int:
    history = RunHistory(args.history)
    try:
        diff = history.diff(args.before, args.after,
                            tolerance=args.tolerance)
    except KeyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    finally:
        history.close()
    if args.json:
        print(json.dumps(diff.to_dict(), indent=2))
    else:
        print(f"run {diff.before_id} -> {diff.after_id}: "
              f"{'PASS' if diff.passed_before else 'FAIL'} -> "
              f"{'PASS' if diff.passed_after else 'FAIL'}"
              f"{'' if diff.same_dataset else '  (WARNING: different datasets)'}")
        for metric, delta in diff.metric_deltas.items():
            print(f"  {metric}: {delta:+.4f}")
        for c in diff.regressions:
            print(f"  REGRESSION {c.id}: faithfulness "
                  f"{c.faithfulness_before} -> {c.faithfulness_after}")
        for c in diff.improvements:
            print(f"  improved   {c.id}: faithfulness "
                  f"{c.faithfulness_before} -> {c.faithfulness_after}")
        if diff.added_cases:
            print(f"  added cases: {list(diff.added_cases)}")
        if diff.removed_cases:
            print(f"  removed cases: {list(diff.removed_cases)}")
    regressed = bool(diff.regressions) or (diff.passed_before
                                           and not diff.passed_after)
    return 1 if regressed else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="llm-eval",
                                description="Dataset-driven LLM regression gate")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="score a dataset and apply the gate")
    run.add_argument("dataset")
    run.add_argument("--out", default=None,
                     help="directory for report.json/report.md/report.html")
    run.add_argument("--generator", choices=["mock", "openai"], default="mock")
    run.add_argument("--min-faithfulness", type=float, default=0.8)
    run.add_argument("--min-relevance", type=float, default=0.3)
    run.add_argument("--min-citation-coverage", type=float, default=0.5)
    run.add_argument("--history", default=None,
                     help="SQLite file to record this run in")
    run.add_argument("--label", default=None,
                     help="label for the recorded run (commit, model, ...)")
    hist = sub.add_parser("history", help="list recorded runs")
    hist.add_argument("--history", required=True)
    hist.add_argument("--limit", type=int, default=20)
    diff = sub.add_parser("diff", help="compare two recorded runs")
    diff.add_argument("before", type=int)
    diff.add_argument("after", type=int)
    diff.add_argument("--history", required=True)
    diff.add_argument("--tolerance", type=float, default=0.05)
    diff.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    return {"run": _cmd_run, "history": _cmd_history,
            "diff": _cmd_diff}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
