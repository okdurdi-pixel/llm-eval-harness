# Evalgate

A regression gate for LLM answers: score a dataset for faithfulness, relevance and citation coverage, and fail CI when quality drops.

![CI](https://img.shields.io/badge/CI-GitHub%20Actions-166534) ![Python](https://img.shields.io/badge/python-3.11%2B-166534) ![License](https://img.shields.io/badge/license-MIT-166534)

**Interactive demo:** open [`web/index.html`](web/index.html) in a browser (works from `file://`, no build step). It shows a real run of the sample dataset — including one deliberately hallucinated answer — and lets you move the gate thresholds.

## Why

Prompt and model changes are usually shipped on vibes: a few manual spot-checks, then hope. Evalgate treats answer quality like any other regression. A versioned JSONL dataset of questions, retrieved sources and expected behaviour runs on every change; deterministic metrics score each answer; thresholds decide pass/fail; the exit code gates the merge.

The metrics are lexical and explainable on purpose. Every failure names the exact sentence that is unsupported or the citation that points nowhere, which is what you need when debugging at 1 a.m. An LLM-as-judge can be layered on later for nuance (see *What production would add*).

## What it does

| Capability | Detail |
|---|---|
| Faithfulness | Fraction of answer sentences supported by the retrieved sources. A sentence stating a number that does not appear in the sources is unsupported, however similar the wording — number swaps are where hallucination hurts most. |
| Answer relevance | Question-term coverage blended with TF cosine, so a detailed on-topic answer is not punished for saying more than the question. |
| Citation coverage | Fraction of sentences carrying a valid `[n]` citation; out-of-range citations are reported by index. |
| CI gate | Mean thresholds plus a per-case faithfulness floor, so one fully hallucinated answer fails the build even when the average looks fine. Exit codes: `0` pass, `1` gate failed, `2` bad input. |
| Reports | JSON for machines, Markdown for pull-request comments. |
| Generators | Stored answers, a labelled extractive mock (offline, deterministic), or any OpenAI-compatible endpoint via environment variables. |

## Architecture

```mermaid
flowchart LR
    D[JSONL dataset] --> R[Runner]
    G[Generator<br/>stored / mock / OpenAI-compatible] --> R
    R --> M[Metrics<br/>faithfulness · relevance · citations]
    M --> Gate{Gate<br/>thresholds + per-case floor}
    Gate -->|pass, exit 0| CI[CI]
    Gate -->|fail, exit 1| CI
    M --> Rep[report.json + report.md]
```

Core is pure Python standard library (`src/eval_harness/`): `dataset.py` validates input with line-numbered errors, `metrics.py` holds the scoring logic, `generators.py` the mock and optional LLM adapter, `runner.py` aggregation and the gate, `report.py` rendering, `cli.py` the entrypoint.

## Quickstart

```bash
python3 demo.py                                   # offline demo, no API keys
python3 -m unittest discover -s tests             # 18 tests
PYTHONPATH=src python3 -m eval_harness.cli run data/sample.jsonl --out reports/
echo $?                                           # 1 — the sample contains a hallucination
```

With a real model (any OpenAI-compatible endpoint):

```bash
OPENAI_API_KEY=... MODEL=gpt-4o-mini \
  PYTHONPATH=src python3 -m eval_harness.cli run data/sample.jsonl --generator openai
```

Dataset format, one JSON object per line:

```json
{"id": "refund-window", "question": "How long do customers have to request a refund?",
 "sources": ["Customers may request a refund within 30 days of purchase."],
 "answer": "Customers may request a refund within 30 days of purchase [1].",
 "expected_keywords": ["30 days"]}
```

`answer` is optional; when absent, the configured generator produces one.

## Example output

Real output of `python3 demo.py` on the bundled sample (trimmed):

```text
=== Scoring answers stored in the dataset (one is hallucinated) ===
# LLM Eval Report — FAIL

| Metric | Mean | Threshold |
|---|---|---|
| Faithfulness | 0.75 | 0.8 |
| Answer relevance | 0.434 | 0.3 |
| Citation coverage | 1.0 | 0.5 |

## Gate failures
- mean faithfulness 0.75 < threshold 0.8
- case hallucinated-sla: faithfulness 0.0 < per-case floor 0.5

| hallucinated-sla | 0.0 | 0.3414 | 1.0 | dataset |
| ↳ unsupported | The service guarantees 100 percent uptime ... [1]. |
```

Regenerating every answer with the mock extractive generator passes the same gate (mean faithfulness 1.0). The mock is extractive by construction, so that result is a sanity check of the pipeline, not a quality claim about any model.

## Design decisions

- **Deterministic metrics over an LLM judge, for the gate.** A judge model is non-deterministic, costs money per run, and can drift when the provider updates it — poor properties for a merge gate. Lexical metrics are reproducible and free. The tradeoff is real: paraphrases with low token overlap can score as unsupported, and subtle semantic errors slip through. The intended production shape is lexical gate on every PR, LLM judge on a nightly sample.
- **Numbers checked verbatim.** "Refunds within 90 days" against a source saying 30 is lexically near-identical and factually wrong. Any number in an answer sentence that is absent from the sources marks the sentence unsupported.
- **Per-case floor in addition to means.** Averages hide catastrophic single cases; users experience the worst answer, not the mean.
- **Stdlib-only core.** The harness runs in any CI image with Python and no install step. The OpenAI adapter uses `urllib` for the same reason. FastAPI/uvicorn are listed as optional in `requirements.txt` only for wrapping the core in an HTTP service.

## What production would add

- A larger, versioned golden dataset harvested from real traffic (with PII scrubbing), plus adversarial cases: conflicting sources, empty retrieval, prompt injection in retrieved text.
- LLM-as-judge scoring (e.g. RAGAS-style faithfulness) on a sampled nightly run, calibrated against human labels, with judge-model version pinned.
- Score history per commit (Postgres) and trend alerts; per-slice breakdowns by intent, language and customer tier.
- Retrieval metrics (recall@k, MRR) alongside answer metrics, so a faithfulness drop can be attributed to retrieval vs generation.
- Parallel case execution and result caching keyed by (dataset hash, prompt hash, model).

## Interview talking points

**Why not just use an LLM judge for everything?**
Cost, latency and non-determinism make it a weak merge gate: the same commit can pass and fail. I use deterministic lexical metrics for the gate and would reserve a judge for sampled offline evaluation, where its nuance is worth the cost and flakiness can be averaged out.

**How does faithfulness work without embeddings?**
Each answer sentence must share most of its content tokens with the retrieved sources, and every number it states must appear verbatim in the sources. That catches invented figures and off-source claims, and every failure points at a specific sentence. It will miss a fluent paraphrase of a wrong claim — a known limitation, stated in the code.

**Why a per-case floor on top of mean thresholds?**
Because a mean of 0.95 can contain one completely fabricated answer. The floor bounds the worst case a user can hit, which is the thing support tickets are made of.

**How would you stop the dataset going stale?**
Harvest real questions from production logs, label expected behaviour, version the dataset with the code, and review failures weekly. A dataset nobody updates becomes a test of last year's product.

**Where does this sit relative to RAGAS / LangSmith?**
Same problem space. Those tools bring LLM judges, tracing and hosted dashboards. This is the dependency-free core of the idea — dataset, metrics, gate, report — built to understand the mechanics and to run anywhere.

## Limitations

Lexical metrics underrate heavy paraphrase and cannot judge tone, completeness beyond keywords, or reasoning quality. The mock generator is extractive and exists for offline demonstration and regression baselining; it is labelled as such in every report (`generated_by: mock-extractive`).

## License

MIT — see [LICENSE](LICENSE). Built by Om Durdi.
