"""Repository tools for the bench agent. Filename: agent.py.

Text-protocol tools (READ/SEARCH/LIST/BASH) rather than provider
tool-calling: any chat model on the free gateway can drive them, results
are bounded, file paths cannot escape the worktree, and every call is
traceable.

BASH is NOT a sandbox: commands run as the harness user with the
worktree as cwd. A conservative denylist blocks the most catastrophic
patterns, timeouts bound runtime, and output is capped — but production
use (or untrusted repos) requires container isolation per the project
security model. Treat BASH output as untrusted data.
"""

import asyncio
import re
from pathlib import Path

from evolve.tracing import TraceRecorder

_MAX_READ_CHARS = 12_000
_MAX_SEARCH_MATCHES = 50
_MAX_LIST_ENTRIES = 100
_SKIP_DIRS = {".git", "__pycache__", ".tox", "node_modules", ".eggs"}
_TEXT_SUFFIXES = {".py", ".rst", ".md", ".txt", ".toml", ".cfg", ".ini", ".yaml", ".yml"}


class RepoTools:
    """Bounded, worktree-confined repository inspection."""

    def __init__(self, worktree: Path) -> None:
        self._root = worktree.resolve()

    def _resolve(self, relative: str) -> Path | None:
        candidate = (self._root / relative).resolve()
        if candidate != self._root and self._root not in candidate.parents:
            return None
        return candidate

    def list_dir(self, relative: str = ".") -> str:
        """List up to 100 entries of a directory (relative to worktree)."""
        target = self._resolve(relative or ".")
        if target is None:
            return "ERROR: path escapes the repository worktree"
        if not target.is_dir():
            return f"ERROR: {relative!r} is not a directory"
        entries = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())
        return "\n".join(entries[:_MAX_LIST_ENTRIES]) or "(empty)"

    def read_file(self, relative: str, start: int | None = None, end: int | None = None) -> str:
        """Read a text file (optionally a 1-based inclusive line range).

        Without a range the file is truncated to a bounded size. With a
        range the selected lines are returned (bounded) so the model can
        read the exact function instead of a truncated whole file.
        """
        target = self._resolve(relative)
        if target is None:
            return "ERROR: path escapes the repository worktree"
        if not target.is_file():
            return f"ERROR: {relative!r} not found"
        try:
            text = target.read_text(encoding="utf-8", errors="strict")
        except (UnicodeDecodeError, OSError) as exc:
            return f"ERROR: cannot read {relative!r} as UTF-8 text ({type(exc).__name__})"
        if start is not None or end is not None:
            lines = text.splitlines()
            first = max(1, start if start is not None else 1)
            last = min(len(lines), end if end is not None else len(lines))
            if first > len(lines):
                return f"ERROR: {relative!r} has only {len(lines)} lines"
            selected = lines[first - 1 : last]
            out = "\n".join(
                f"{n}: {line}" for n, line in zip(range(first, last + 1), selected, strict=False)
            )
            if len(out) > _MAX_READ_CHARS:
                out = out[:_MAX_READ_CHARS] + "\n…[truncated]"
            return out or "(empty range)"
        if len(text) > _MAX_READ_CHARS:
            total_lines = text.count("\n") + 1
            return (
                text[:_MAX_READ_CHARS]
                + f"\n…[truncated, {len(text)} chars / {total_lines} lines total; "
                "use READ <path> <start> <end> to read a specific range]"
            )
        return text

    def search(self, pattern: str, relative: str = ".") -> str:
        """Regex-search text files; up to 50 match lines."""
        target = self._resolve(relative or ".")
        if target is None:
            return "ERROR: path escapes the repository worktree"
        try:
            regex = re.compile(pattern)
        except re.error as exc:
            return f"ERROR: invalid regex: {exc}"
        files = [target] if target.is_file() else sorted(target.rglob("*"))
        matches: list[str] = []
        for path in files:
            if len(matches) >= _MAX_SEARCH_MATCHES:
                break
            if path.is_dir() or any(part in _SKIP_DIRS for part in path.parts):
                continue
            if path.suffix not in _TEXT_SUFFIXES:
                continue
            try:
                lines = path.read_text(encoding="utf-8", errors="strict").splitlines()
            except (UnicodeDecodeError, OSError):
                continue
            for number, line in enumerate(lines, 1):
                if regex.search(line):
                    rel = path.relative_to(self._root)
                    matches.append(f"{rel}:{number}: {line.strip()[:200]}")
                    if len(matches) >= _MAX_SEARCH_MATCHES:
                        break
        return "\n".join(matches) or "(no matches)"


_READ_RANGE_RE = re.compile(r"^(?P<path>.+?)\s+(?P<a>\d+)(?:[-:.]?\s*(?P<b>\d+))?$")


def dispatch_action(tools: RepoTools, action: str, argument: str) -> str:
    """Run one parsed action (READ/SEARCH/LIST) and return its result text.

    READ accepts an optional 1-based line range: ``path start``,
    ``path start end``, or ``path start-end``. A bare ``path start`` reads
    from that line to the end of the file.
    """
    if action == "READ":
        match = _READ_RANGE_RE.match(argument.strip())
        if match:
            start = int(match.group("a"))
            end = int(match.group("b")) if match.group("b") else None
            return tools.read_file(match.group("path").strip(), start, end)
        return tools.read_file(argument.strip())
    if action == "LIST":
        return tools.list_dir(argument)
    return tools.search(argument)


_BASH_TIMEOUT_S = 60.0
_BASH_MAX_OUTPUT = 20_000

# Conservative denylist for the most catastrophic shell patterns. This is
# NOT a security boundary (see module docstring); real isolation needs a
# container. Keep patterns narrow to avoid false positives on normal work.
_BASH_DENY = (
    re.compile(r"rm\s+(-[a-zA-Z]*[rf][a-zA-Z]*\s+)+/(?:\s|$)"),  # rm -rf /
    re.compile(r"rm\s+-[a-zA-Z]*r[a-zA-Z]*\s+/(?:\s|$)"),
    re.compile(r":\(\)\s*\{\s*:\|:&\s*\};\s*:"),  # fork bomb
    re.compile(r"\bmkfs(?:\.\w+)?\b"),
    re.compile(r"\bdd\b[^|;&]*\bof=/dev/(?:sd|nvme|disk)"),
    re.compile(r"\bshutdown\b|\breboot\b|\bhalt\b|\bpoweroff\b"),
    re.compile(r">\s*/dev/(?:sd|nvme|disk|sda)"),
    re.compile(r"\bchmod\s+(-[a-zA-Z]+\s+)*0?777\s+/(?:\s|$)"),
    re.compile(r"\bsudo\b"),
    re.compile(r"\bcurl\b[^|;&]*\|\s*(?:ba)?sh"),  # curl | sh
    re.compile(r"\bwget\b[^|;&]*\|\s*(?:ba)?sh"),
)


def guard_bash(command: str) -> str | None:
    """Return a rejection reason if ``command`` matches a denied pattern."""
    for pattern in _BASH_DENY:
        if pattern.search(command):
            return "ERROR: command blocked by safety denylist (destructive/system operation)"
    return None


async def run_bash(
    worktree: Path,
    command: str,
    trace: TraceRecorder | None = None,
    timeout_s: float = _BASH_TIMEOUT_S,
) -> str:
    """Bounded denylist-checked bash execution in the worktree (traced)."""
    rejected = guard_bash(command)
    if rejected:
        return rejected
    if not command.strip():
        return "ERROR: empty command"
    try:
        proc = await asyncio.create_subprocess_exec(
            "bash",
            "-c",
            command,
            cwd=str(worktree),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        return f"ERROR: cannot start bash: {exc}"
    timed_out = False
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        timed_out = True
        proc.kill()
        out_b, err_b = await proc.communicate()
    stdout = out_b.decode("utf-8", errors="replace")[:_BASH_MAX_OUTPUT]
    stderr = err_b.decode("utf-8", errors="replace")[:_BASH_MAX_OUTPUT]
    exit_code = None if timed_out else proc.returncode
    if trace is not None:
        await trace.record(
            "subprocess",
            label="bash_tool",
            argv=["bash", "-c", command],
            cwd=str(worktree),
            exit_code=exit_code,
            timed_out=timed_out,
            stdout=stdout,
            stderr=stderr,
        )
    if timed_out:
        return (
            f"ERROR: command timed out after {timeout_s:.0f}s and was killed\n"
            f"partial stdout:\n{stdout}"
        )
    parts = [f"exit={exit_code}"]
    if stdout:
        parts.append(f"stdout:\n{stdout}")
    if stderr:
        parts.append(f"stderr:\n{stderr}")
    return "\n".join(parts)


_WRITE_MAX_FILES = 8


def dispatch_write(worktree: Path, files_text: str) -> str:
    """Apply model-authored whole-file blocks to the worktree.

    Expects repeated blocks of the form::

        <<<WRITE path/to/file.py
        <full new file content>
        >>>

    Paths are resolved like RepoTools paths (cannot escape the worktree).
    Binary/oversized files are rejected. Returns a per-file report.
    """
    reports: list[str] = []
    blocks = re.findall(r"<<<WRITE (.+?)\n(.*?)^>>>", files_text, re.DOTALL | re.MULTILINE)
    if not blocks:
        return "ERROR: no <<<WRITE ... >>> blocks found"
    if len(blocks) > _WRITE_MAX_FILES:
        return f"ERROR: too many files ({len(blocks)} > {_WRITE_MAX_FILES})"
    for path_text, content in blocks:
        path_text = path_text.strip()
        candidate = (worktree / path_text).resolve()
        root = worktree.resolve()
        if candidate != root and root not in candidate.parents:
            reports.append(f"REJECTED {path_text}: path escapes the worktree")
            continue
        if candidate.suffix in {".pyc", ".so", ".png", ".jpg", ".gif"}:
            reports.append(f"REJECTED {path_text}: binary file")
            continue
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_text(content.rstrip("\n") + "\n", encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            reports.append(f"ERROR {path_text}: {type(exc).__name__}: {exc}")
            continue
        reports.append(f"WROTE {path_text} ({len(content)} chars)")
    return "\n".join(reports)
