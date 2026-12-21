"""JSONL dataset loading and validation.

Each line: {"id", "question", "sources": [...], "answer"?: str,
"expected_keywords"?: [...]}. `answer` is optional: when absent the runner
generates one with the configured generator (mock by default).
"""
from __future__ import annotations
import json
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class EvalCase:
    id: str
    question: str
    sources: tuple[str, ...]
    answer: str | None = None
    expected_keywords: tuple[str, ...] = ()

class DatasetError(ValueError):
    """Raised with the offending line number for a malformed dataset."""

def load_dataset(path: str | Path) -> list[EvalCase]:
    cases=[]; seen=set()
    for lineno, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row=json.loads(line)
        except json.JSONDecodeError as e:
            raise DatasetError(f"line {lineno}: invalid JSON: {e}") from e
        for field in ("id","question","sources"):
            if field not in row:
                raise DatasetError(f"line {lineno}: missing field {field!r}")
        if not isinstance(row["sources"], list) or not all(isinstance(s,str) for s in row["sources"]):
            raise DatasetError(f"line {lineno}: sources must be a list of strings")
        if row["id"] in seen:
            raise DatasetError(f"line {lineno}: duplicate id {row['id']!r}")
        seen.add(row["id"])
        cases.append(EvalCase(str(row["id"]), str(row["question"]), tuple(row["sources"]),
                              row.get("answer"), tuple(row.get("expected_keywords", ()))))
    if not cases:
        raise DatasetError("dataset is empty")
    return cases
