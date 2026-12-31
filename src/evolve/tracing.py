"""Append-only message/tool tracing with secret redaction. Filename: tracing.py.

Trace files are JSONL: one event per line with a monotonic sequence
number, UTC timestamp and run id. Payloads are size-bounded and secrets
(configured values plus common key shapes) are redacted before writing,
so trace files are safe to keep and share for debugging/benchmarks.
"""

import asyncio
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"nvapi-[A-Za-z0-9_-]{8,}"),
    re.compile(r"hf_[A-Za-z0-9]{8,}"),
    re.compile(r"AIza[A-Za-z0-9_-]{8,}"),
    re.compile(r"gho_[A-Za-z0-9]{8,}"),
    re.compile(r"(?i)authorization[\s:=]*bearer\s+\S+"),
    re.compile(r"(?i)(api[_-]?key|password|secret|token)[\s:=]+\S+"),
)

REDACTED = "[REDACTED]"


def redact_text(text: str, secrets: tuple[str, ...] = ()) -> str:
    """Replace configured secret values and key-shaped strings with REDACTED."""
    result = text
    for secret in secrets:
        if secret:
            result = result.replace(secret, REDACTED)
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(REDACTED, result)
    return result


def _redact(obj: Any, secrets: tuple[str, ...], depth: int = 0) -> Any:
    if depth > 8:
        return REDACTED
    if isinstance(obj, str):
        return redact_text(obj, secrets)
    if isinstance(obj, dict):
        return {str(k): _redact(v, secrets, depth + 1) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_redact(v, secrets, depth + 1) for v in obj]
    return obj


class TraceRecorder:
    """Async append-only JSONL trace writer for one run."""

    def __init__(
        self,
        path: Path,
        run_id: str,
        secrets: tuple[str, ...] = (),
        max_field_chars: int = 8000,
    ) -> None:
        self.path = path
        self.run_id = run_id
        self._secrets = secrets
        self._max_field_chars = max_field_chars
        self._seq = 0
        self._lock = asyncio.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(exist_ok=True)

    def _truncate(self, text: str) -> str:
        if len(text) <= self._max_field_chars:
            return text
        return text[: self._max_field_chars] + f"…[truncated {len(text)} chars]"

    async def record_event(self, event: dict[str, Any]) -> None:
        """Write one event dict (with ``event_type``) as a JSON line."""
        event_type = str(event.get("event_type", "event"))
        fields = {k: v for k, v in event.items() if k != "event_type"}
        await self.record(event_type, **fields)

    async def record(self, event_type: str, **fields: Any) -> None:
        """Write one redacted, bounded trace event."""
        async with self._lock:
            self._seq += 1
            payload: dict[str, Any] = {
                "seq": self._seq,
                "ts": datetime.now(UTC).isoformat(),
                "run_id": self.run_id,
                "event_type": event_type,
            }
            for key, value in fields.items():
                redacted = _redact(value, self._secrets)
                if isinstance(redacted, str):
                    redacted = self._truncate(redacted)
                payload[key] = redacted
            line = json.dumps(payload, ensure_ascii=False, default=str)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
