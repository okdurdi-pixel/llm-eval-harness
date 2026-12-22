# Architecture decision records

## ADR-1: Deterministic lexical metrics for the merge gate, LLM judge later

**Context.** Faithfulness can be scored by an LLM judge (RAGAS-style) or
by lexical overlap against sources. A merge gate must give the same
verdict for the same commit, run on every PR, and fail with an actionable
reason.

**Decision.** The gate uses deterministic lexical metrics only. An
LLM judge is the documented production layer for sampled nightly
evaluation, calibrated against human labels with the judge model pinned.

**Consequences.** Zero cost, no flakiness, every failure names the exact
unsupported sentence. The cost is real and stated: paraphrases underrate,
subtle semantic errors pass. Accepting that trade explicitly is better
than a non-deterministic gate developers learn to re-run until green.

## ADR-2: Numbers are checked verbatim, with units

**Context.** "Refunds within 90 days" against a source saying 30 is
lexically near-identical and factually wrong. Number swaps are where
hallucination hurts most (prices, SLAs, dosages, deadlines).

**Decision.** Any number in an answer sentence that is absent from the
sources marks the sentence unsupported, regardless of token overlap. The
numeric-claim checker goes further: each number is paired with its unit
word, so "30 business days" vs "30 calendar days" is a unit mismatch,
and any unsupported claim fails the case (accuracy floor 1.0).

**Consequences.** The highest-severity, most detectable hallucination
class is gated hardest. Formatting variants (`1,000` vs `1000`, `99.90`
vs `99.9`) can false-positive — acceptable in a gate whose failures are
human-reviewed, and preferable to normalising numbers into equivalence
classes that hide real changes.

## ADR-3: Per-case floors in addition to mean thresholds

**Context.** Mean faithfulness of 0.95 can contain one completely
fabricated answer. Users experience the worst answer, not the mean, and
support tickets are made of single cases.

**Decision.** The gate combines mean thresholds with a per-case
faithfulness floor (0.5), invalid-citation failure, missing-keyword
failure and the numeric-claim floor. Each failure names its case.

**Consequences.** One catastrophic case blocks a merge even when the
average improves — occasionally annoying, always informative. Floors are
configurable per deployment, but removing them reintroduces exactly the
failure mode the gate exists to catch.

## ADR-4: Run history in SQLite, diffs keyed by dataset hash

**Context.** A single gate verdict cannot answer "when did quality start
slipping?" or "which cases regressed between prompt versions?". Hosted
eval platforms solve this with dashboards; a CI tool needs something
that works offline and survives as a build artifact.

**Decision.** Runs are recorded to a SQLite file with an operator label
(commit, model, prompt version), aggregates, full report JSON and a
SHA-256 hash of dataset content (questions/sources/keywords — stored
answers excluded, since regenerating answers is what is being compared).
`diff` reports metric deltas, per-case faithfulness regressions beyond a
tolerance (default 0.05), added/removed cases, and warns when datasets
differ. It exits 1 on regression so it can gate deploys like `run`
gates merges.

**Consequences.** Trend and regression analysis with zero infrastructure;
the DB file is cacheable in CI. No multi-writer concurrency or alerting —
that is the Postgres production swap, with identical diff semantics.

## ADR-5: The mock generator is extractive and labelled everywhere

**Context.** The demo and CI smoke test must run offline with no API
keys, but a fake generator that scores well could be mistaken for a
quality claim.

**Decision.** The mock picks the source sentences most relevant to the
question and cites them — faithful by construction — and every report
labels its answers `generated_by: mock-extractive`. Its passing score is
documented as a pipeline sanity check, not a model result.

**Consequences.** The full path (dataset → generate → score → gate →
report → history) is testable deterministically. Nobody can honestly
quote the mock's faithfulness as product quality, because the label
travels with the number.
