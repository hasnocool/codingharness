"""Tracing + SWE-bench runner tests (mock transport, temp git repo)."""

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from evolve.agent import EvolveFreeChatModel
from evolve.bench import BenchRunner, load_jsonl
from evolve.bench.dataset import BenchInstance
from evolve.bench.runner import extract_patch
from evolve.providers import (
    ChatRequest,
    FreeModelRouter,
    Message,
    OpenAICompatibleClient,
    ZeroCostPolicy,
)
from evolve.providers.catalog import PROVIDER_BY_ID
from evolve.tracing import TraceRecorder, redact_text

REF = "groq:openai/gpt-oss-120b"
FIX_PATCH = (
    "diff --git a/calc.py b/calc.py\n"
    "--- a/calc.py\n"
    "+++ b/calc.py\n"
    "@@ -1,2 +1,2 @@\n"
    " def add(a, b):\n"
    "-    return a - b\n"
    "+    return a + b\n"
)


def _handler(content: str) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
            },
        )

    return httpx.MockTransport(handle)


def _groq_router(handler: httpx.MockTransport, **kwargs: Any) -> FreeModelRouter:
    client = OpenAICompatibleClient(
        PROVIDER_BY_ID["groq"],
        api_key=SecretStr("test-key"),
        transport=handler,
    )
    return FreeModelRouter({"groq": client}, ZeroCostPolicy(), preferences=(REF,), **kwargs)


def test_redact_text_hides_keys() -> None:
    text = "token sk-abcdefgh12345678 and Bearer abcdefghijklmnop"
    redacted = redact_text(text, secrets=("abcdefghijklmnop",))
    assert "sk-abcdefgh12345678" not in redacted
    assert "abcdefghijklmnop" not in redacted
    assert "[REDACTED]" in redacted


@pytest.mark.asyncio
async def test_trace_recorder_redacts_and_sequences(tmp_path: Path) -> None:
    path = tmp_path / "trace.jsonl"
    recorder = TraceRecorder(path, run_id="r1", secrets=("hunter2-secret",))
    await recorder.record("model_request", content="pw hunter2-secret sk-abcdefgh12345678")
    lines = path.read_text().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["seq"] == 1 and row["run_id"] == "r1" and row["event_type"] == "model_request"
    assert "hunter2-secret" not in lines[0] and "sk-abcdefgh" not in lines[0]


@pytest.mark.asyncio
async def test_router_emits_message_trace_events() -> None:
    events: list[dict[str, Any]] = []

    async def on_trace(event: dict[str, Any]) -> None:
        events.append(event)

    router = _groq_router(_handler("hi"), on_trace=on_trace)
    try:
        await router.complete(
            ChatRequest(messages=(Message("user", "hello trace"),), model_ref=REF)
        )
    finally:
        await router.aclose()
    kinds = [e["event_type"] for e in events]
    assert kinds == ["model_request", "model_response"]
    assert events[0]["messages"] == [{"role": "user", "content": "hello trace"}]
    assert events[1]["content"] == "hi"
    assert events[1]["verified_free"] is True


def test_extract_patch_variants() -> None:
    fenced = f"here you go:\n```diff\n{FIX_PATCH}```\ndone"
    assert extract_patch(fenced).startswith("diff --git")
    assert extract_patch(FIX_PATCH).startswith("diff --git")
    assert extract_patch("no patch here") == ""


def test_pytest_args_node_paths_and_bare_names() -> None:
    assert BenchRunner._pytest_args(("tests/test_x.py::test_y",)) == ["tests/test_x.py::test_y"]
    assert BenchRunner._pytest_args(("test_sinc", "test_ccode")) == [
        "-k",
        "test_sinc or test_ccode",
    ]


def test_load_jsonl(tmp_path: Path) -> None:
    path = tmp_path / "bench.jsonl"
    path.write_text(
        json.dumps(
            {
                "instance_id": "o/r-1",
                "repo": "o/r",
                "base_commit": "abc123",
                "problem_statement": "broken",
                "FAIL_TO_PASS": ["tests/test_x.py::test_y"],
                "PASS_TO_PASS": [],
            }
        )
        + "\n"
    )
    instances = load_jsonl(path)
    assert len(instances) == 1
    assert instances[0].fail_to_pass == ("tests/test_x.py::test_y",)
    # HF SWE-bench encodes list fields as JSON strings
    parsed = BenchInstance.from_row(
        {"instance_id": "x", "FAIL_TO_PASS": '["a::t1", "b::t2"]', "PASS_TO_PASS": "[]"}
    )
    assert parsed.fail_to_pass == ("a::t1", "b::t2")


def _read_text(path: Path) -> str:
    return path.read_text()


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return out.stdout.strip()


def _make_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=60)
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (repo / "conftest.py").write_text("")
    tests = repo / "tests"
    tests.mkdir()
    (tests / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    return repo, _git(repo, "rev-parse", "HEAD")


@pytest.mark.asyncio
async def test_bench_run_resolves_temp_instance(tmp_path: Path) -> None:
    repo, sha = _make_repo(tmp_path)
    instance = BenchInstance(
        instance_id="test__calc-1",
        repo=str(repo),
        base_commit=sha,
        problem_statement="add(a, b) should return a + b but returns a - b",
        fail_to_pass=("tests/test_calc.py::test_add",),
    )
    content = f"```diff\n{FIX_PATCH}```"
    router = _groq_router(_handler(content))
    runner = BenchRunner(
        router,
        EvolveFreeChatModel(router=router, model_ref=REF),
        repos_dir=tmp_path / "repos",
        trace_dir=tmp_path / "traces",
        test_timeout_s=120.0,
    )
    out = tmp_path / "results.jsonl"
    try:
        summary = await runner.run([instance], out)
    finally:
        await router.aclose()
    assert summary["total"] == 1
    assert summary["resolved"] == 1
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert rows[0]["status"] == "resolved"
    trace_text = _read_text(Path(rows[0]["trace_file"]))
    events = [json.loads(line)["event_type"] for line in trace_text.splitlines()]
    assert "model_request" in events
    assert "model_response" in events
    assert "patch_applied" in events
    assert "subprocess" in events
    assert "bench_instance_end" in events
    # worktree cleaned up: repo has no leftover worktrees
    assert "wt" not in _git(repo, "worktree", "list")
