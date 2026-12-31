"""Repository inspection tools for the bench agent. Filename: agent.py.

Text-protocol tools (READ/SEARCH/LIST) rather than provider tool-calling:
any chat model on the free gateway can drive them, results are bounded,
paths cannot escape the worktree, and every call is traceable.
"""

import re
from pathlib import Path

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

    def read_file(self, relative: str) -> str:
        """Read a text file, truncated to a bounded size."""
        target = self._resolve(relative)
        if target is None:
            return "ERROR: path escapes the repository worktree"
        if not target.is_file():
            return f"ERROR: {relative!r} not found"
        try:
            text = target.read_text(encoding="utf-8", errors="strict")
        except (UnicodeDecodeError, OSError) as exc:
            return f"ERROR: cannot read {relative!r} as UTF-8 text ({type(exc).__name__})"
        if len(text) > _MAX_READ_CHARS:
            return text[:_MAX_READ_CHARS] + f"\n…[truncated, {len(text)} chars total]"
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


def dispatch_action(tools: RepoTools, action: str, argument: str) -> str:
    """Run one parsed action (READ/SEARCH/LIST) and return its result text."""
    if action == "READ":
        return tools.read_file(argument)
    if action == "LIST":
        return tools.list_dir(argument)
    return tools.search(argument)
