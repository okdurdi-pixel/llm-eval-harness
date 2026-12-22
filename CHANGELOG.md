# Changelog

All notable changes to Evalgate are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-21

### Added
- Numeric-claim checker: every number an answer states is paired with
  its unit word and checked against the sources, catching unit swaps
  ("30 business days" vs "30 calendar days") that verbatim number
  matching misses. Any unsupported claim fails the case.
- SQLite run history (`--history runs.db --label <commit|model>`) with
  dataset content hashing, a `history` listing command, and a `diff`
  command reporting metric deltas and per-case faithfulness regressions
  (exit 1 on regression, so it can gate deploys).
- Standalone HTML report (`report.html`, written alongside JSON and
  Markdown) with all model/dataset strings escaped.
- Documentation: `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (5 ADRs).
- Rebuilt interactive demo (`web/index.html`): run switcher, per-case
  inspector with unsupported sentences and numeric claims, gate
  threshold sliders, metric chart, Markdown/JSON report views — metrics
  reimplemented in JS and verified against the Python scores.

### Changed
- README rebuilt with diagrams, feature matrix, captured demo output,
  CLI/API reference, performance numbers and security considerations.
- Markdown report gains a numeric-claim-accuracy row; aggregates and
  JSON report include the new metric and per-case claims.

## [1.0.0] - 2026-12-21

### Added
- Dataset-driven regression gate over JSONL: faithfulness (with
  verbatim number checking), answer relevance and citation coverage.
- CI gate combining mean thresholds with a per-case faithfulness floor,
  invalid-citation and expected-keyword failures; exit codes 0/1/2.
- Generators: stored answers, labelled extractive mock (offline,
  deterministic), optional OpenAI-compatible adapter via env vars.
- JSON and Markdown reports naming the exact unsupported sentences.
- Interactive demo page and 18 unit tests; stdlib-only core.
