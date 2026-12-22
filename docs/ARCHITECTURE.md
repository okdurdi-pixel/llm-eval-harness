# Evalgate architecture

Evalgate is a regression gate for LLM answers: a versioned dataset of
questions, retrieved sources and expected behaviour is scored with
deterministic metrics, thresholds decide pass/fail, and the exit code
gates the merge. It is built to run in any CI image with Python and no
install step — standard library only.

## Components

| Module | Responsibility |
|---|---|
| `dataset.py` | JSONL loading/validation with line-numbered errors; duplicate IDs rejected; `answer` optional (generated when absent) |
| `text.py` | Tokenisation, sentence splitting, TF cosine, token containment — shared by all metrics |
| `metrics.py` | Faithfulness, answer relevance, citation coverage, numeric-claim checker; every score traceable to sentences/claims |
| `generators.py` | Stored answers, labelled extractive mock (offline, deterministic), optional OpenAI-compatible adapter via env vars (`urllib` only) |
| `runner.py` | Aggregation, gate (mean thresholds + per-case floors), keyword checks |
| `report.py` | JSON (machines), Markdown (PR comments), standalone HTML (escaped, self-contained) |
| `history.py` | SQLite run history keyed by label + dataset hash; regression diffs between runs |
| `cli.py` | `run` / `history` / `diff` subcommands; exit codes 0 pass, 1 gate/regression, 2 bad input |

## Data flow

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
    Hist --> Diff[diff: metric deltas<br/>+ case regressions]
```

## The gate, precisely

A run fails if any of these hold (defaults in `EvalConfig`, all
configurable):

- mean faithfulness < 0.8, mean relevance < 0.3, or mean citation
  coverage < 0.5;
- any single case's faithfulness < 0.5 (per-case floor — averages hide
  catastrophic single answers, and users experience the worst answer);
- any case has an unsupported numeric claim (accuracy < 1.0) — invented
  figures are the highest-severity hallucination class the harness can
  detect deterministically;
- any citation points outside the source list, or an expected keyword is
  missing.

Every failure names the case and, for faithfulness/numeric claims, the
exact sentence or claim. A gate that only says "0.74 < 0.8" sends the
debugging session back to manual spot-checks, which is the workflow this
tool exists to replace.

## Metrics and their limits

All metrics are lexical and explainable. Faithfulness requires most of a
sentence's content tokens to appear in the sources **and** every number
to appear verbatim; the numeric-claim checker additionally pairs each
number with its unit word, so "30 business days" against "30 calendar
days" fails even though 30 matches. Relevance blends question-term recall
with TF cosine so detailed on-topic answers are not punished for saying
more than the question. Known limits, stated plainly: heavy paraphrase
underrates, fluent-but-wrong claims with high token overlap can pass, and
tone/completeness beyond keywords are unmeasured. That is the trade for
determinism, zero cost and reproducibility in a merge gate; an LLM judge
belongs in a sampled nightly run (see DECISIONS.md).

## Failure modes

| Failure | Behaviour |
|---|---|
| Malformed dataset line | `DatasetError` with line number; CLI exit 2 (distinct from gate failure) |
| Duplicate case IDs | Rejected at load — diffs and floors are keyed by ID |
| Empty dataset | Rejected; a gate over zero cases would pass vacuously |
| Generator endpoint down / no API key | Exit 2 with the reason; never silently falls back to mock |
| Mock answers mistaken for model quality | Labelled `generated_by: mock-extractive` in every report; extractive by construction, so its pass is a pipeline sanity check |
| Diff across different datasets | Flagged (`same_dataset: false` + CLI warning) via dataset content hash; stored answers excluded from the hash so regeneration stays comparable |
| Model output containing markup | HTML report escapes all answer/dataset strings |

## Scaling path

The core stays a library; production wraps it. Dataset harvested from
real traffic (PII-scrubbed) and versioned with the code, with adversarial
slices (conflicting sources, empty retrieval, injection in retrieved
text). Retrieval metrics (recall@k, MRR) alongside answer metrics so a
faithfulness drop can be attributed to retrieval vs generation. History
moves from SQLite to Postgres with trend alerts and per-slice breakdowns
(intent, language, tier). Parallel case execution with result caching
keyed by (dataset hash, prompt hash, model). LLM-as-judge scoring
(RAGAS-style) on a nightly sample, judge model pinned and calibrated
against human labels — layered on top of the deterministic gate, not
replacing it.
