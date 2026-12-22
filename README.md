# Evalgate

A regression gate for LLM answers: score a dataset for faithfulness, relevance, citation coverage and numeric-claim accuracy, and fail CI when quality drops.

![CI](https://img.shields.io/badge/CI-GitHub%20Actions-166534) ![Tests](https://img.shields.io/badge/tests-32-166534) ![Python](https://img.shields.io/badge/python-3.11%2B-166534) ![License](https://img.shields.io/badge/license-MIT-166534)

**Interactive demo:** open [`web/index.html`](web/index.html) in a browser (works from `file://`, no build step). It scores the real sample dataset live — including one deliberately hallucinated answer — and lets you move the gate thresholds, inspect per-case failures, and diff the two runs. The JavaScript metrics are verified to reproduce the Python scores exactly.

## Why this exists

Prompt and model changes are usually shipped on vibes: a few manual spot-checks, then hope. The failure mode is well known — a prompt tweak fixes one answer and quietly breaks three others, and nobody notices until users do.

Evalgate treats answer quality like any other regression. A versioned JSONL dataset of questions, retrieved sources and expected behaviour runs on every change; deterministic metrics score each answer; thresholds decide pass/fail; the exit code gates the merge. Runs are recorded to SQLite so "when did faithfulness start slipping, and which cases regressed?" is a query, not an archaeology project.

The metrics are lexical and explainable on purpose. Every failure names the exact sentence that is unsupported or the numeric claim that does not check out, which is what you need when debugging at 1 a.m. An LLM-as-judge can be layered on later for nuance (see *How this maps to production*) — but a non-deterministic, paid, drifting judge is a poor merge gate.

## Features

| Capability | Detail |
|---|---|
| Faithfulness | Fraction of answer sentences supported by the retrieved sources. A sentence stating a number absent from the sources is unsupported, however similar the wording — number swaps are where hallucination hurts most. |
| Numeric-claim checker | Every number is paired with its unit word and checked against the sources: "30 business days" against "30 calendar days" fails as a unit mismatch even though 30 matches. Any unsupported claim fails the case. |
| Answer relevance | Question-term coverage blended with TF cosine, so a detailed on-topic answer is not punished for saying more than the question. |
| Citation coverage | Fraction of sentences carrying a valid `[n]` citation; out-of-range citations reported by index and fail the gate. |
| CI gate | Mean thresholds **plus** per-case floors, so one fully hallucinated answer fails the build even when the average looks fine. Exit codes: `0` pass, `1` gate failed, `2` bad input. |
| Run history & diff | Runs recorded to SQLite with a label (commit/model/prompt) and dataset content hash. `diff` reports metric deltas and per-case regressions, warns on dataset mismatch, exits 1 on regression. |
| Reports | JSON for machines, Markdown for pull-request comments, standalone HTML (all model output escaped). |
| Generators | Stored answers, a labelled extractive mock (offline, deterministic), or any OpenAI-compatible endpoint via environment variables. |

## Architecture

```mermaid
flowchart LR
    D[JSONL dataset] --> V[validate<br/>line-numbered errors]
    V --> G{answer stored?}
    G -->|yes| S[score_case]
    G -->|no| Gen[generator<br/>mock / OpenAI-compatible]
    Gen --> S
    S --> M[faithfulness · relevance<br/>citations · numeric claims]
    M --> Gate{gate: means +<br/>per-case floors}
    Gate -->|exit 0| CI[CI merge]
    Gate -->|exit 1| CI
    M --> Rep[report.json / .md / .html]
    M --> Hist[(SQLite history<br/>label + dataset hash)]
    Hist --> Diff[diff: deltas + regressions]
```

```mermaid
sequenceDiagram
    participant CI
    participant CLI as eval_harness.cli
    participant R as runner
    participant H as RunHistory (SQLite)
    CI->>CLI: run data/sample.jsonl --history runs.db --label $GIT_SHA
    CLI->>R: load, generate missing answers, score, gate
    R-->>CLI: report (aggregates, failures, per-case scores)
    CLI->>H: record run (label + dataset hash)
    CLI-->>CI: Markdown report + exit 0/1
    CI->>CLI: diff 12 13 --history runs.db
    CLI-->>CI: regressions named per case, exit 1 if any
```

Core is pure Python standard library (`src/eval_harness/`): `dataset.py` validates input, `metrics.py` holds scoring, `generators.py` the mock and optional LLM adapter, `runner.py` aggregation and the gate, `report.py` rendering, `history.py` persistence and diffs, `cli.py` the entrypoint. Detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/DECISIONS.md](docs/DECISIONS.md).

## Quickstart

```bash
python3 demo.py                                   # offline demo, no API keys
python3 -m unittest discover -s tests             # 32 tests
PYTHONPATH=src python3 -m eval_harness.cli run data/sample.jsonl --out reports/
echo $?                                           # 1 — the sample contains a hallucination
```

With run history and a real model (any OpenAI-compatible endpoint):

```bash
PYTHONPATH=src python3 -m eval_harness.cli run data/sample.jsonl \
    --history runs.db --label prompt-v2
PYTHONPATH=src python3 -m eval_harness.cli history --history runs.db
PYTHONPATH=src python3 -m eval_harness.cli diff 1 2 --history runs.db
OPENAI_API_KEY=... PYTHONPATH=src python3 -m eval_harness.cli \
    run data/sample.jsonl --generator openai
```

Dataset format, one JSON object per line:

```json
{"id": "refund-window", "question": "How long do customers have to request a refund?",
 "sources": ["Customers may request a refund within 30 days of purchase."],
 "answer": "Customers may request a refund within 30 days of purchase [1].",
 "expected_keywords": ["30 days"]}
```

`answer` is optional; when absent, the configured generator produces one. `expected_keywords` is optional; missing keywords fail the case.

## Demo output

Real output of `python3 demo.py` on the bundled sample (trimmed). First, scoring the stored answers — one is deliberately hallucinated:

```text
=== Scoring answers stored in the dataset (one is hallucinated) ===
# LLM Eval Report — FAIL

Cases: 4

| Metric | Mean | Threshold |
|---|---|---|
| Faithfulness | 0.75 | 0.8 |
| Answer relevance | 0.434 | 0.3 |
| Citation coverage | 1.0 | 0.5 |
| Numeric claim accuracy | 0.75 | 1.0 |

## Gate failures

- mean faithfulness 0.75 < threshold 0.8
- case hallucinated-sla: faithfulness 0.0 < per-case floor 0.5
- case hallucinated-sla: unsupported numeric claims
  [{'value': '100', 'unit': 'percent', 'supported': False,
    'reason': 'number not in sources'}]

| hallucinated-sla | 0.0 | 0.3414 | 1.0 | dataset |
| ↳ unsupported | The service guarantees 100 percent uptime with a full
  refund for any downtime [1]. | | | |
```

Regenerating every answer with the mock extractive generator passes the same gate (mean faithfulness 1.0, numeric claim accuracy 1.0). The mock is extractive by construction, so that result is a sanity check of the pipeline, not a quality claim about any model — and it is labelled `generated_by: mock-extractive` in every report.

Recording and listing runs:

```text
$ python -m eval_harness.cli run data/sample.jsonl --history runs.db --label stored-answers
... (report as above) ...
recorded run #1 in runs.db        # exit code 1: gate failed, run still recorded

$ python -m eval_harness.cli history --history runs.db
  id  result   faith   relev  label
   1  FAIL      0.75   0.434  stored-answers
```

## API reference

### CLI

| Command | Purpose | Exit codes |
|---|---|---|
| `run DATASET [--out DIR] [--generator mock\|openai] [--min-faithfulness F] [--min-relevance F] [--min-citation-coverage F] [--history DB] [--label TEXT]` | Score a dataset, print Markdown report, optionally write `report.json`/`.md`/`.html` and record the run | 0 pass, 1 gate failed, 2 bad input |
| `history --history DB [--limit N]` | List recorded runs, newest first | 0 |
| `diff BEFORE AFTER --history DB [--tolerance F] [--json]` | Metric deltas, per-case faithfulness regressions/improvements, added/removed cases; warns if datasets differ | 0 no regression, 1 regressed, 2 unknown run |

### Library

```python
import sys; sys.path.insert(0, "src")
from eval_harness import score_case, run_dataset, EvalConfig, RunHistory, dataset_hash
from eval_harness.dataset import load_dataset

score = score_case("What is the refund window?",
                   "The refund window is 30 days [1].",
                   ["The refund window is 30 days."])
# CaseScore(faithfulness=1.0, answer_relevance=..., citation_coverage=1.0,
#           numeric_claim_accuracy=1.0, numeric_claims=(...), ...)

cases = load_dataset("data/sample.jsonl")
report = run_dataset(cases, EvalConfig(min_faithfulness=0.85))
report.passed, report.aggregates, report.failures
history = RunHistory("runs.db")
run_id = history.record(report, label="prompt-v2", dataset_sha256=dataset_hash(cases))
diff = history.diff(1, run_id)   # .regressions, .metric_deltas, .same_dataset
```

### Gate rules (defaults, all configurable via `EvalConfig`)

| Rule | Default |
|---|---|
| Mean faithfulness / relevance / citation coverage | ≥ 0.8 / 0.3 / 0.5 |
| Per-case faithfulness floor | ≥ 0.5 for every case |
| Numeric-claim accuracy | 1.0 for every case (any unsupported claim fails) |
| Invalid citations, missing expected keywords | fail the case |

## Design decisions and tradeoffs

| Decision | Alternative | Why this way | Cost |
|---|---|---|---|
| Deterministic lexical metrics for the gate | LLM-as-judge for everything | Same commit, same verdict; free; failures name the sentence | Paraphrase underrates; subtle semantic errors pass |
| Numbers checked verbatim, with units | Token overlap only | "90 days" vs "30 days" is lexically identical and factually wrong | Format variants (`1,000` vs `1000`) can false-positive |
| Per-case floors plus means | Means only | Users experience the worst answer, not the average | One bad case blocks merges whose average improved |
| SQLite history + dataset hash | Hosted dashboard / no history | Offline, CI-cacheable, diffs are fair comparisons | No multi-writer concurrency or alerting |
| Extractive mock, labelled everywhere | Fake "LLM" that scores well | Full pipeline testable offline; label travels with the number | Mock pass must never be quoted as model quality |
| Stdlib-only core, `urllib` adapter | Framework + SDKs | Runs in any CI image with no install step | Hand-rolled HTTP for the optional generator |

Full rationale: [docs/DECISIONS.md](docs/DECISIONS.md).

## Performance

Local measurements (Python 3.12, single thread, sample-dataset cases replicated to 1,000):

| Operation | Result |
|---|---|
| Score 1,000 cases (all four metrics) | 0.71 s ≈ 1,400 cases/s |
| Record a 1,000-case run to SQLite history | ~25 ms/run |
| Diff two 1,000-case runs | ~83 ms |

Scoring is never the bottleneck next to model generation; the point of the numbers is that the gate adds well under a second to CI for a dataset of this size, with no API cost. Local/synthetic — your dataset size and answer length will move them.

## Security considerations

- **Dataset and answers are untrusted input.** HTML reports escape every model/dataset string; a `<script>` in an answer renders as text (tested). Treat answers as markup-hostile everywhere they are displayed.
- **API keys come from the environment only** (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `MODEL`), are never written to reports or history, and the adapter talks only to the configured base URL.
- **History stores answers.** The SQLite file contains full reports, including model answers — keep it with the same care as CI artifacts, and scrub PII from datasets harvested from real traffic before recording runs.
- **No silent fallback.** If the OpenAI generator is requested without a key, the CLI exits 2 rather than quietly scoring mock answers as if they were the model's.
- **Gate integrity:** thresholds live in code/CI config, datasets are versioned with the code, and diffs flag dataset changes — quietly weakening the dataset to pass the gate shows up as a hash change.

## How this maps to production

| Here | Production swap |
|---|---|
| 4-case bundled sample | Larger golden dataset harvested from real traffic (PII-scrubbed), versioned, with adversarial slices: conflicting sources, empty retrieval, injection in retrieved text |
| Lexical metrics only | LLM-as-judge (RAGAS-style) on a sampled nightly run, judge model pinned and calibrated against human labels |
| Answer metrics only | Retrieval metrics (recall@k, MRR) alongside, so drops attribute to retrieval vs generation |
| SQLite history file | Postgres score history per commit, trend alerts, per-slice breakdowns (intent, language, tier) |
| Sequential scoring | Parallel case execution, result caching keyed by (dataset hash, prompt hash, model) |
| CLI + report files | PR-comment bot posting the Markdown diff; dashboard over the same history data |

None of the production column is in this codebase (no RAGAS, LangSmith or hosted tracing); it is the honest upgrade path.

## Roadmap

- Retrieval metrics (recall@k, MRR) when datasets carry gold source IDs.
- Per-slice aggregates via case metadata (intent/language/tier).
- Judge-model adapter behind the same `score_case` interface for sampled runs.
- Dataset linting: near-duplicate cases, stale expected keywords, coverage report.
- Baseline pinning: `diff` against a named baseline label in CI without run IDs.

## Interview Q&A

**Why not just use an LLM judge for everything?**
Cost, latency and non-determinism make it a weak merge gate: the same commit can pass and fail, and developers learn to re-run until green. Deterministic lexical metrics gate the merge; a judge belongs in sampled offline evaluation where its nuance is worth the cost and flakiness can be averaged out.

**How does faithfulness work without embeddings?**
Each answer sentence must share most of its content tokens with the retrieved sources, and every number it states must appear verbatim — with the right unit. That catches invented figures and off-source claims, and every failure points at a specific sentence. It will miss a fluent paraphrase of a wrong claim; that limitation is stated in the code and README.

**Why a per-case floor on top of mean thresholds?**
Because a mean of 0.95 can contain one completely fabricated answer. The floor bounds the worst case a user can hit, which is the thing support tickets are made of.

**What does the numeric-claim checker add over faithfulness?**
Specificity and unit awareness. Faithfulness says "this sentence is unsupported"; the claim checker says "`100 percent`: number not in sources" or "`30 business`: unit mismatch". It also fails the case on any unsupported claim, because invented figures are the highest-severity hallucination class this harness can detect deterministically.

**How do you know a diff is a fair comparison?**
Each run stores a SHA-256 hash of dataset content — questions, sources, keywords — deliberately excluding stored answers, since regenerating answers is what is being compared. If hashes differ, the diff says so instead of silently comparing different datasets.

**How would you stop the dataset going stale?**
Harvest real questions from production logs, label expected behaviour, version the dataset with the code, review failures weekly, and track slice coverage. A dataset nobody updates becomes a test of last year's product.

**Where does this sit relative to RAGAS / LangSmith?**
Same problem space. Those tools bring LLM judges, tracing and hosted dashboards. This is the dependency-free core of the idea — dataset, metrics, gate, history, diff — built to understand the mechanics and to run anywhere.

## Limitations

Lexical metrics underrate heavy paraphrase and cannot judge tone, completeness beyond keywords, or reasoning quality. Number formatting variants can false-positive. The mock generator is extractive and exists for offline demonstration and regression baselining; it is labelled as such in every report.

## Repository layout

```text
src/eval_harness/  dataset.py · text.py · metrics.py · generators.py
                   runner.py · report.py · history.py · cli.py
data/sample.jsonl  4 cases, one deliberately hallucinated
tests/             metrics, runner/gate, history/claims/HTML (32 tests)
docs/              ARCHITECTURE.md · DECISIONS.md
web/index.html     interactive gate explorer (self-contained, file://)
demo.py            offline demo: stored answers fail, mock regen passes
```

## License

MIT — see [LICENSE](LICENSE). Built by Om Durdi.
