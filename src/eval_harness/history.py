"""Persistent run history (SQLite) and regression diffs between runs.

A single gate result answers "is this change acceptable?". History
answers the follow-ups: "when did faithfulness start slipping?", "which
cases regressed between Tuesday's prompt and today's?", "did the model
swap move relevance or just citations?". Each run stores its aggregates
plus the full per-case report JSON, keyed by an operator label (commit
SHA, prompt version, model name) and a hash of the dataset, so diffs
across different datasets are flagged instead of silently compared.

Stdlib sqlite3 only; the database is a plain file the CI job can cache
or upload as an artifact. Production would use Postgres and trend
alerts (see docs/ARCHITECTURE.md), but the diff semantics stay the same.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from .runner import EvalReport

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    label TEXT NOT NULL,
    dataset_sha256 TEXT NOT NULL,
    passed INTEGER NOT NULL,
    aggregates TEXT NOT NULL,   -- JSON
    report TEXT NOT NULL        -- full EvalReport.to_dict() JSON
);
CREATE INDEX IF NOT EXISTS idx_runs_label ON runs(label);
"""

METRICS = ("faithfulness", "answer_relevance", "citation_coverage",
           "numeric_claim_accuracy")


def dataset_hash(cases) -> str:
    """Stable hash of dataset content (ids, questions, sources, keywords).

    Stored answers are excluded on purpose: regenerating answers is the
    thing being compared, so it must not change the dataset identity.
    """
    rows = [{"id": c.id, "question": c.question, "sources": list(c.sources),
             "expected_keywords": list(c.expected_keywords)} for c in cases]
    canonical = json.dumps(rows, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CaseDelta:
    id: str
    faithfulness_before: float
    faithfulness_after: float

    @property
    def delta(self) -> float:
        return round(self.faithfulness_after - self.faithfulness_before, 4)


@dataclass(frozen=True)
class RunDiff:
    before_id: int
    after_id: int
    same_dataset: bool
    passed_before: bool
    passed_after: bool
    metric_deltas: dict[str, float]
    regressions: tuple[CaseDelta, ...]   # faithfulness dropped > tolerance
    improvements: tuple[CaseDelta, ...]
    added_cases: tuple[str, ...]
    removed_cases: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "before_id": self.before_id, "after_id": self.after_id,
            "same_dataset": self.same_dataset,
            "passed_before": self.passed_before,
            "passed_after": self.passed_after,
            "metric_deltas": self.metric_deltas,
            "regressions": [{"id": c.id, "before": c.faithfulness_before,
                             "after": c.faithfulness_after,
                             "delta": c.delta} for c in self.regressions],
            "improvements": [{"id": c.id, "before": c.faithfulness_before,
                              "after": c.faithfulness_after,
                              "delta": c.delta} for c in self.improvements],
            "added_cases": list(self.added_cases),
            "removed_cases": list(self.removed_cases),
        }


class RunHistory:
    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def record(self, report: EvalReport, label: str,
               dataset_sha256: str = "") -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO runs (ts, label, dataset_sha256, passed,"
                " aggregates, report) VALUES (?, ?, ?, ?, ?, ?)",
                (datetime.now(timezone.utc).isoformat(), label,
                 dataset_sha256, int(report.passed),
                 json.dumps(report.aggregates),
                 json.dumps(report.to_dict())))
            self._conn.commit()
            return int(cur.lastrowid)

    def list_runs(self, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, ts, label, dataset_sha256, passed, aggregates"
                " FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{"id": r["id"], "ts": r["ts"], "label": r["label"],
                 "dataset_sha256": r["dataset_sha256"],
                 "passed": bool(r["passed"]),
                 "aggregates": json.loads(r["aggregates"])} for r in rows]

    def get(self, run_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return {"id": row["id"], "ts": row["ts"], "label": row["label"],
                "dataset_sha256": row["dataset_sha256"],
                "passed": bool(row["passed"]),
                "aggregates": json.loads(row["aggregates"]),
                "report": json.loads(row["report"])}

    def diff(self, before_id: int, after_id: int,
             tolerance: float = 0.05) -> RunDiff:
        """Compare two runs. A case regresses when its faithfulness drops
        by more than ``tolerance`` (default 0.05, so float noise and
        one-token wording changes do not page anyone)."""
        before, after = self.get(before_id), self.get(after_id)
        if before is None or after is None:
            missing = before_id if before is None else after_id
            raise KeyError(f"no run with id {missing}")
        deltas = {}
        for m in METRICS:
            if m in before["aggregates"] and m in after["aggregates"]:
                deltas[m] = round(after["aggregates"][m]
                                  - before["aggregates"][m], 4)
        b_cases = {c["id"]: c for c in before["report"]["cases"]}
        a_cases = {c["id"]: c for c in after["report"]["cases"]}
        regressions, improvements = [], []
        for cid in sorted(b_cases.keys() & a_cases.keys()):
            delta = CaseDelta(
                cid, b_cases[cid]["scores"]["faithfulness"],
                a_cases[cid]["scores"]["faithfulness"])
            if delta.delta < -tolerance:
                regressions.append(delta)
            elif delta.delta > tolerance:
                improvements.append(delta)
        return RunDiff(
            before_id, after_id,
            same_dataset=bool(before["dataset_sha256"])
            and before["dataset_sha256"] == after["dataset_sha256"],
            passed_before=before["passed"], passed_after=after["passed"],
            metric_deltas=deltas,
            regressions=tuple(sorted(regressions, key=lambda c: c.delta)),
            improvements=tuple(sorted(improvements, key=lambda c: -c.delta)),
            added_cases=tuple(sorted(a_cases.keys() - b_cases.keys())),
            removed_cases=tuple(sorted(b_cases.keys() - a_cases.keys())))

    def close(self) -> None:
        with self._lock:
            self._conn.close()
