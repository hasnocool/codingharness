"""SWE-bench instance loading (local JSONL or Hugging Face). Filename: dataset.py.

Instances follow the SWE-bench schema (``princeton-nlp/SWE-bench*``):
``instance_id``, ``repo``, ``base_commit``, ``problem_statement``,
``hints_text``, ``patch``, ``test_patch``, ``FAIL_TO_PASS``, ``PASS_TO_PASS``.
An optional ``test_cmd`` list field overrides the derived pytest command.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BenchInstance:
    """One SWE-bench task instance."""

    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str
    fail_to_pass: tuple[str, ...] = ()
    pass_to_pass: tuple[str, ...] = ()
    hints_text: str = ""
    gold_patch: str = ""
    test_patch: str = ""
    test_cmd: tuple[str, ...] = ()

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "BenchInstance":
        """Build an instance from a SWE-bench dataset row."""

        def _str_tuple(value: Any) -> tuple[str, ...]:
            if isinstance(value, list):
                return tuple(str(v) for v in value)
            if isinstance(value, str) and value.strip().startswith("["):
                # HF SWE-bench stores list fields as JSON-encoded strings.
                import json

                try:
                    parsed = json.loads(value)
                except json.JSONDecodeError:
                    return ()
                if isinstance(parsed, list):
                    return tuple(str(v) for v in parsed)
            return ()

        return cls(
            instance_id=str(row.get("instance_id", "")),
            repo=str(row.get("repo", "")),
            base_commit=str(row.get("base_commit", "")),
            problem_statement=str(row.get("problem_statement", "")),
            fail_to_pass=_str_tuple(row.get("FAIL_TO_PASS")),
            pass_to_pass=_str_tuple(row.get("PASS_TO_PASS")),
            hints_text=str(row.get("hints_text", "") or ""),
            gold_patch=str(row.get("patch", "") or ""),
            test_patch=str(row.get("test_patch", "") or ""),
            test_cmd=_str_tuple(row.get("test_cmd")),
        )


def load_jsonl(path: Path, limit: int | None = None) -> tuple[BenchInstance, ...]:
    """Load instances from a local SWE-bench-format JSONL file."""
    import json

    instances: list[BenchInstance] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        instances.append(BenchInstance.from_row(json.loads(line)))
        if limit is not None and len(instances) >= limit:
            break
    return tuple(instances)


def load_hf(
    dataset: str, split: str = "test", limit: int | None = None
) -> tuple[BenchInstance, ...]:
    """Load instances from Hugging Face (requires the ``bench`` extra)."""
    try:
        from datasets import load_dataset as _load
    except ImportError as exc:
        raise RuntimeError("datasets is not installed; run `uv sync --extra bench`") from exc
    rows = _load(dataset, split=split)
    instances = [BenchInstance.from_row(dict(row)) for row in rows]
    return tuple(instances[:limit]) if limit is not None else tuple(instances)


def load_dataset(
    source: str,
    limit: int | None = None,
    instance_ids: tuple[str, ...] = (),
) -> tuple[BenchInstance, ...]:
    """Load from a ``.jsonl`` path or an ``hf:<dataset>`` / bare HF name."""
    if source.endswith(".jsonl") or Path(source).exists():
        instances = load_jsonl(Path(source), limit=None)
    else:
        name = source.removeprefix("hf:")
        instances = load_hf(name, limit=None)
    if instance_ids:
        wanted = set(instance_ids)
        instances = tuple(i for i in instances if i.instance_id in wanted)
    return instances[:limit] if limit is not None else instances
