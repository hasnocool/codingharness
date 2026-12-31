"""SWE-bench runner: generate patch, apply in a worktree, run tests. Filename: runner.py.

The agent inspects the worktree through bounded READ/SEARCH/LIST actions
(see ``agent.py``) before emitting a patch, with ``git apply --check``
repair turns. Remaining limitations: no code execution/edit tools (the
model only reads and finally emits a diff), test execution assumes a
Python/pytest environment already set up in the cloned repo and runs
locally in a detached git worktree (no Docker isolation; official
SWE-bench Docker evaluation is a separate step). Every model message,
tool call, patch step and test run is written to a per-instance trace
file via ``TraceRecorder``.
"""

import asyncio
import json
import re
import shutil
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from evolve.bench.agent import (
    RepoTools,
    dispatch_action,
    dispatch_write,
    run_bash,
)
from evolve.bench.dataset import BenchInstance
from evolve.providers import FreeModelRouter
from evolve.tracing import TraceRecorder

_TEMPLATE = (
    "Fix the GitHub issue below in repository {repo} at base commit {base_commit}.\n"
    "\n"
    "You may inspect the repository first. Reply with exactly one action block.\n"
    "Arguments are plain text: paths and literal search patterns WITHOUT quotes\n"
    "(SEARCH treats the argument as a Python regex). One action block:\n"
    "```action\nREAD <relative/path> [start] [end]\n```\n"
    "(READ with start/end reads only those 1-based lines — prefer this for large\n"
    "files; a bare READ of a large file is truncated.)\n"
    "or\n"
    "```action\nSEARCH <pattern>\n```\n"
    "or\n"
    "```action\nLIST <relative/dir>\n```\n"
    "or run a shell command in the worktree (60s timeout, output bounded;\n"
    "no sudo, no destructive/system commands — they are blocked):\n"
    "```action\nBASH <command>\n```\n"
    "\n"
    "To edit, repeat for each file:\n"
    "<<<WRITE <relative/path>\n"
    "<complete new contents of the file>\n"
    ">>>\n"
    "\n"
    "Alternatively you may reply with ONLY a ```diff fenced block containing the\n"
    "unified diff patch. Do not explain outside the blocks.\n"
    "\n"
    "Issue:\n{problem}{hints}{feedback}"
)

_ACTION_RE = re.compile(r"```action\s*\n\s*(READ|SEARCH|LIST|BASH)\b[ \t]*(.*?)\s*```", re.DOTALL)
_WRITE_RE = re.compile(r"<<<WRITE .+?\n.*?^>>>", re.DOTALL | re.MULTILINE)


def extract_patch(text: str) -> str:
    """Extract a unified diff from model output (fenced block or raw diff)."""
    fenced = re.search(r"```(?:diff|patch)\n(.*?)```", text, re.DOTALL)
    if fenced:
        return fenced.group(1).strip() + "\n"
    start = text.find("diff --git ")
    if start >= 0:
        return text[start:].strip() + "\n"
    return ""


@dataclass(frozen=True)
class CmdResult:
    """Bounded result of one traced subprocess run."""

    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False


async def _run_cmd(
    argv: Sequence[str],
    cwd: Path | None,
    timeout_s: float,
    trace: TraceRecorder | None = None,
    label: str = "",
    max_output_chars: int = 200_000,
) -> CmdResult:
    """Run one bounded subprocess (async, cancellation-propagating)."""
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd) if cwd is not None else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    timed_out = False
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        timed_out = True
        proc.kill()
        out_b, err_b = await proc.communicate()
    stdout = out_b.decode("utf-8", errors="replace")[:max_output_chars]
    stderr = err_b.decode("utf-8", errors="replace")[:max_output_chars]
    result = CmdResult(
        exit_code=None if timed_out else proc.returncode,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
    )
    if trace is not None:
        await trace.record(
            "subprocess",
            label=label,
            argv=list(argv),
            cwd=str(cwd) if cwd is not None else None,
            exit_code=result.exit_code,
            timed_out=timed_out,
            stdout=stdout,
            stderr=stderr,
        )
    return result


class BenchRunner:
    """Runs SWE-bench instances end-to-end with per-instance tracing."""

    def __init__(
        self,
        router: FreeModelRouter,
        model: BaseChatModel,
        repos_dir: Path,
        trace_dir: Path,
        secrets: tuple[str, ...] = (),
        test_timeout_s: float = 600.0,
        agent_steps: int = 8,
        turn_timeout_s: float = 240.0,
    ) -> None:
        self._router = router
        self._model = model
        self._repos_dir = repos_dir
        self._trace_dir = trace_dir
        self._secrets = secrets
        self._test_timeout_s = test_timeout_s
        self._agent_steps = agent_steps
        self._turn_timeout_s = turn_timeout_s

    async def _ensure_repo(self, instance: BenchInstance, trace: TraceRecorder) -> Path:
        repo_ref = instance.repo
        local = Path(repo_ref)
        if await asyncio.to_thread(local.exists):
            return local
        dest = self._repos_dir / repo_ref.replace("/", "__")
        if await asyncio.to_thread((dest / ".git").exists):
            return dest
        url = (
            repo_ref
            if repo_ref.startswith(("http", "/", "."))
            else f"https://github.com/{repo_ref}.git"
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        result = await _run_cmd(
            ["git", "clone", "--quiet", url, str(dest)],
            cwd=None,
            timeout_s=600.0,
            trace=trace,
            label="git_clone",
        )
        if result.exit_code != 0:
            raise RuntimeError(f"failed to clone {repo_ref}: {result.stderr[:500]}")
        return dest

    async def _generate_patch(
        self,
        instance: BenchInstance,
        worktree: Path,
        trace: TraceRecorder,
        scratch: Path,
    ) -> tuple[str, bool]:
        """Agentic patch loop: inspect via READ/SEARCH/LIST, then emit changes.

        Each step is one model call. Action blocks run bounded RepoTools
        and feed results back as tool-result messages; WRITE blocks apply
        whole-file edits directly (patch captured via ``git diff``,
        ``already_applied=True``); a diff block is validated with
        ``git apply --check`` and repaired (error fed back) while steps
        remain. Returns ``(patch, already_applied)``.
        """
        tools = RepoTools(worktree)
        prompt = _TEMPLATE.format(
            repo=instance.repo,
            base_commit=instance.base_commit,
            problem=instance.problem_statement,
            hints=f"\nHints:\n{instance.hints_text}" if instance.hints_text else "",
            feedback="",
        )
        messages: list[BaseMessage] = [
            SystemMessage(content="You are a precise software engineer."),
            HumanMessage(content=prompt),
        ]
        patch = ""
        for step in range(1, self._agent_steps + 1):
            try:
                # Overall wall-clock deadline per turn: free-tier models
                # occasionally loop to the output cap for many minutes,
                # and per-chunk HTTP timeouts never fire while bytes flow.
                response = await asyncio.wait_for(
                    self._model.ainvoke(messages), timeout=self._turn_timeout_s
                )
            except TimeoutError:
                await trace.record(
                    "agent_turn_timeout", step=step, timeout_seconds=self._turn_timeout_s
                )
                messages.append(AIMessage(content="(timed out)"))
                messages.append(
                    HumanMessage(
                        content="Your previous reply timed out (too long). "
                        "Reply with ONE short action block or a short diff."
                    )
                )
                continue
            content = str(response.content)
            await trace.record("agent_turn", step=step, content=content)
            action_match = _ACTION_RE.search(content)
            if action_match:
                action = action_match.group(1).upper()
                # Strip surrounding quotes/backticks models like to wrap
                # arguments in (SEARCH matches them literally otherwise).
                argument = action_match.group(2).strip().strip("\"'")
                if action == "BASH":
                    result = await run_bash(worktree, argument, trace)
                else:
                    result = dispatch_action(tools, action, argument)
                await trace.record(
                    "tool_call", step=step, tool=action, argument=argument, result=result
                )
                messages.append(AIMessage(content=content))
                messages.append(
                    HumanMessage(content=f"[tool result for {action} {argument}]\n{result}")
                )
                continue
            if _WRITE_RE.search(content):
                write_report = dispatch_write(worktree, content)
                await trace.record(
                    "tool_call", step=step, tool="WRITE", argument="files", result=write_report
                )
                messages.append(AIMessage(content=content))
                if write_report.startswith("ERROR") or "REJECTED" in write_report:
                    messages.append(HumanMessage(content=f"[write result]\n{write_report}"))
                    continue
                diff_result = await _run_cmd(
                    ["git", "diff"],
                    cwd=worktree,
                    timeout_s=60.0,
                    trace=trace,
                    label="git_diff_after_write",
                )
                patch = diff_result.stdout if diff_result.exit_code == 0 else ""
                await trace.record(
                    "patch_extracted",
                    step=step,
                    patch_chars=len(patch),
                    patch=patch,
                    source="git_diff_after_write",
                )
                if patch:
                    return patch, True
                messages.append(
                    HumanMessage(content="[write result]\nNo changes were produced; try again.")
                )
                continue
            patch = extract_patch(content)
            await trace.record("patch_extracted", step=step, patch_chars=len(patch), patch=patch)
            messages.append(AIMessage(content=content))
            if not patch:
                messages.append(
                    HumanMessage(
                        content="No unified diff found. Inspect with an action block "
                        "or reply with only a ```diff block."
                    )
                )
                continue
            patch_file = scratch / "candidate.patch"
            patch_file.write_text(patch, encoding="utf-8")
            check = await _run_cmd(
                ["git", "apply", "--check", str(patch_file)],
                cwd=worktree,
                timeout_s=60.0,
                trace=trace,
                label="git_apply_check",
            )
            if check.exit_code == 0:
                return patch, False
            messages.append(
                HumanMessage(
                    content=(
                        f"`git apply --check` failed (exit {check.exit_code}):\n"
                        f"{check.stderr}\n"
                        "Your diff is malformed. Do NOT retry a diff: instead "
                        "write the complete corrected file(s) using the "
                        "<<<WRITE path ... >>> blocks."
                    )
                )
            )
        return patch, False

    @staticmethod
    def _pytest_args(names: Sequence[str]) -> list[str]:
        """Pytest args for SWE-bench test ids.

        Node paths (``path::test``) are passed positionally; bare test
        function names (common in SWE-bench, e.g. SymPy) become a ``-k``
        expression, mirroring how the official harness selects them.
        """
        if all("::" in n or "/" in n for n in names):
            return list(names)
        expr = " or ".join(names)
        return ["-k", expr]

    async def _run_tests(
        self,
        instance: BenchInstance,
        worktree: Path,
        trace: TraceRecorder,
    ) -> tuple[bool | None, dict[str, Any]]:
        """Run FAIL_TO_PASS (and PASS_TO_PASS) tests; None means not run."""
        details: dict[str, Any] = {}
        if instance.test_cmd:
            fail_cmd: list[str] = list(instance.test_cmd)
        elif instance.fail_to_pass:
            fail_cmd = [
                sys.executable,
                "-m",
                "pytest",
                *self._pytest_args(instance.fail_to_pass),
                "-q",
                "--no-header",
            ]
        else:
            return None, {"reason": "no FAIL_TO_PASS tests and no test_cmd"}
        fail = await _run_cmd(
            fail_cmd,
            cwd=worktree,
            timeout_s=self._test_timeout_s,
            trace=trace,
            label="test_fail_to_pass",
        )
        details["fail_to_pass_exit"] = fail.exit_code
        resolved = fail.exit_code == 0
        if instance.pass_to_pass and not instance.test_cmd:
            pass_cmd = [
                sys.executable,
                "-m",
                "pytest",
                *self._pytest_args(instance.pass_to_pass),
                "-q",
                "--no-header",
            ]
            passed = await _run_cmd(
                pass_cmd,
                cwd=worktree,
                timeout_s=self._test_timeout_s,
                trace=trace,
                label="test_pass_to_pass",
            )
            details["pass_to_pass_exit"] = passed.exit_code
            resolved = resolved and passed.exit_code == 0
        return resolved, details

    async def run_instance(self, instance: BenchInstance, run_dir: Path) -> dict[str, Any]:
        """Run one instance; writes its trace file and returns a result row."""
        safe_id = instance.instance_id.replace("/", "_")
        trace = TraceRecorder(
            run_dir / f"{safe_id}.trace.jsonl", run_id=instance.instance_id, secrets=self._secrets
        )
        self._router.set_on_trace(trace.record_event)
        row: dict[str, Any] = {"instance_id": instance.instance_id}
        worktree: Path | None = None
        repo_path: Path | None = None
        scratch = Path(tempfile.mkdtemp(prefix="evolve-bench-"))
        try:
            await trace.record(
                "bench_instance_start",
                repo=instance.repo,
                base_commit=instance.base_commit,
                fail_to_pass=list(instance.fail_to_pass),
                pass_to_pass=list(instance.pass_to_pass),
            )
            repo_path = await self._ensure_repo(instance, trace)
            worktree = scratch / "wt"
            add = await _run_cmd(
                ["git", "worktree", "add", "--detach", str(worktree), instance.base_commit],
                cwd=repo_path,
                timeout_s=120.0,
                trace=trace,
                label="git_worktree_add",
            )
            if add.exit_code != 0:
                raise RuntimeError(f"worktree add failed: {add.stderr[:500]}")
            patch, already_applied = await self._generate_patch(instance, worktree, trace, scratch)
            if not patch:
                row.update(status="error", resolved=False, error="no valid patch generated")
                return row
            if already_applied:
                # WRITE-based edits are already in the worktree; the patch
                # was captured via `git diff` for provenance only.
                await trace.record("patch_applied", patch=patch, source="write_tool")
            else:
                patch_file = scratch / "candidate.patch"
                patch_file.write_text(patch, encoding="utf-8")
                applied = await _run_cmd(
                    ["git", "apply", str(patch_file)],
                    cwd=worktree,
                    timeout_s=60.0,
                    trace=trace,
                    label="git_apply",
                )
                if applied.exit_code != 0:
                    row.update(status="unresolved", resolved=False, error="patch failed to apply")
                    return row
                await trace.record("patch_applied", patch=patch)
            if instance.test_patch:
                test_patch_file = scratch / "test.patch"
                test_patch_file.write_text(instance.test_patch, encoding="utf-8")
                test_applied = await _run_cmd(
                    ["git", "apply", str(test_patch_file)],
                    cwd=worktree,
                    timeout_s=60.0,
                    trace=trace,
                    label="git_apply_test_patch",
                )
                if test_applied.exit_code != 0:
                    row.update(status="error", resolved=False, error="test patch failed to apply")
                    return row
            resolved, details = await self._run_tests(instance, worktree, trace)
            if resolved is None:
                row.update(status="skipped", resolved=False, **details)
            else:
                row.update(
                    status="resolved" if resolved else "unresolved",
                    resolved=resolved,
                    patch=patch,
                    **details,
                )
            return row
        except Exception as exc:  # per-instance isolation: bench continues
            await trace.record(
                "bench_instance_error", error_type=type(exc).__name__, error=str(exc)
            )
            row.update(status="error", resolved=False, error=f"{type(exc).__name__}: {exc}")
            return row
        finally:
            self._router.set_on_trace(None)
            if worktree is not None and repo_path is not None:
                if (repo_path / ".git").exists():
                    await _run_cmd(
                        ["git", "worktree", "remove", "--force", str(worktree)],
                        cwd=repo_path,
                        timeout_s=60.0,
                        label="git_worktree_remove",
                    )
            shutil.rmtree(scratch, ignore_errors=True)
            await trace.record("bench_instance_end", status=row.get("status", "unknown"))

    async def run(
        self,
        instances: Sequence[BenchInstance],
        out_jsonl: Path,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """Run all instances sequentially; append one result row per instance."""
        run_id = run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        run_dir = self._trace_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        out_jsonl.parent.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, Any]] = []
        for instance in instances:
            row = await self.run_instance(instance, run_dir)
            row["trace_file"] = str(
                run_dir / f"{instance.instance_id.replace('/', '_')}.trace.jsonl"
            )
            rows.append(row)
            with out_jsonl.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, default=str) + "\n")
        summary: dict[str, Any] = {
            "run_id": run_id,
            "total": len(rows),
            "resolved": sum(1 for r in rows if r.get("resolved")),
            "unresolved": sum(1 for r in rows if r.get("status") == "unresolved"),
            "errors": sum(1 for r in rows if r.get("status") == "error"),
            "skipped": sum(1 for r in rows if r.get("status") == "skipped"),
            "results_file": str(out_jsonl),
            "trace_dir": str(run_dir),
        }
        (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return summary


async def run_bench(
    router: FreeModelRouter,
    model: BaseChatModel,
    instances: Sequence[BenchInstance],
    repos_dir: Path,
    trace_dir: Path,
    out_jsonl: Path,
    secrets: tuple[str, ...] = (),
    test_timeout_s: float = 600.0,
    agent_steps: int = 8,
) -> dict[str, Any]:
    """Convenience wrapper: run instances and return the summary dict."""
    runner = BenchRunner(
        router,
        model,
        repos_dir,
        trace_dir,
        secrets=secrets,
        test_timeout_s=test_timeout_s,
        agent_steps=agent_steps,
    )
    return await runner.run(instances, out_jsonl)
