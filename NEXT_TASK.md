# Project Evolve — Next Task

## Current milestone
M0 — Executable foundation

## Bootstrap status
The repository is initialized with the Python package, configuration, FastAPI lifecycle, asynchronous database connectivity, Alembic migration, health endpoints, tests, CI and architecture/operating documents.

## Completed
- [x] Initialize repository and product mission.
- [x] Define Python 3.12+ baseline and async-first standards.
- [x] Define modular architecture and domain boundaries.
- [x] Add configuration, structured logging, database and application lifecycle foundation.
- [x] Add initial database migration and Alembic environment/template.
- [x] Add liveness/readiness endpoints and SQLite-backed API tests.
- [x] Add PostgreSQL Docker Compose service and CI workflow.
- [x] Document architecture, technical specification, roadmap, data model, trace schema, security, testing and operations.
- [x] Specialize model access to hosted free tiers only: zero-cost policy (paid/unverified models blocked before any request; `EVOLVE_MODEL_ALLOW_PAID_MODELS=true` override logs a warning), OpenAI-compatible async gateway for Groq/OpenRouter/Gemini/Cerebras (`src/evolve/providers/`), fallback routing with cooldowns, `GET /api/v1/models`, `evolve models list [--live]`, docs/config updates. `httpx` moved to runtime dependencies; generated `uv.lock` needs committing after review.
- [x] Execute clean local installation and full verification (local Python 3.12 via uv; PostgreSQL/CI items below still outstanding).
- [ ] Resolve the initial GitHub Actions failures.
- [ ] Complete independent M0 review.

## Verification evidence and limitations
- SWE-bench + tracing (branch `feat/swe-bench-tracing`): added `evolve.tracing.TraceRecorder` (JSONL, redaction, bounded fields), router trace events (`model_request` with full messages, `model_response`, `model_error`, `model_blocked`; failures never break calls), `EVOLVE_TRACE_DIRECTORY` app wiring, and `evolve.bench` (JSONL/HF dataset loading incl. HF JSON-string list fields and bare test-name `-k` derivation; worktree-isolated **agentic** patch generation — READ/SEARCH/LIST tools, bounded, worktree-confined, traced — with `git apply --check` repair, test-patch application, bounded pytest runs, `evolve bench list|run` CLI; `datasets` as bench extra). Tests: pytest 39 passed incl. temp-git-repo end-to-end resolved runs with trace assertions, tool tests, and turn-timeout tests.
- Live e2e findings (real instances via `openrouter/free`, $0): traces show genuine repo inspection (`SEARCH 'def trigsimp'` etc.), escape-guard errors handled as tool results, and per-turn tracing. One hang found and fixed: a free-tier model generated 131,072 tokens over 922s; per-chunk HTTP timeouts never fire while bytes flow. Safeguards: router output-token cap (`EVOLVE_MODEL_MAX_OUTPUT_TOKENS`, default 8192) and per-agent-turn wall-clock deadline (`--turn-timeout`, default 240s, traced as `agent_turn_timeout` and fed back as a short-reply instruction). After fixes: full sympy run completed in minutes with clean tool behavior. Resolutions still 0 — v1 free models inspect without converging to appliable diffs; harness mechanics verified end-to-end on real instances.
- Earlier (pre-agent) live run (`sympy__sympy-11870`, zero-context): clone/worktree/model attempts traced fully; patch failed to apply → unresolved. Run artifacts (repo clones, results) gitignored.
- Quota-providers-only restriction (branch `feat/quota-providers-only`): `EVOLVE_MODEL_ALLOWED_PROVIDERS` defaults to `["openrouter", "nvidia"]`; non-allowlisted providers are blocked by policy (even curated-free, even under paid override), default routing skips them, and `/api/v1/models` + `evolve models list` report the allowlist. Live-verified: default `evolve agent` run routes to `openrouter/free` ($0, PASS); explicit `--model-ref groq:...` now fails with "provider not in allowed providers". Other providers' keys remain in `.env` for re-enablement by editing the allowlist. Tests: pytest 27 passed, ruff/mypy clean.
- LangChain/LangGraph integration (branch `feat/langchain-langgraph-agent`, based on `feat/free-tier-model-gateway`): added `langchain-core`/`langgraph` dependencies, `EvolveFreeChatModel` adapter delegating to `FreeModelRouter` (sync `_generate` refuses to block a running loop), and a bounded LangGraph draft->critique loop (`evolve.agent`), plus `evolve agent "task"` CLI. Tests use mock transport (no network): metadata/role-mapping, paid-model blocking before HTTP, revise-once-then-PASS, pass-first-time, and max-rounds termination. Live checks: `evolve agent` against Groq free model completed rounds=1 PASS at $0. Bug found via live check and fixed: LangChain `human`/`ai` message types must map to OpenAI-style `user`/`assistant` roles (Groq returns HTTP 400 otherwise); regression test added.
- Per-provider live chat smoke (2026-12-30, via adapter/router, 512 max tokens): PASS — Groq (gpt-oss-20b/120b), OpenRouter (`openrouter/free` after catalog fix; stale llama-3.3:free entry 404ed and was replaced), Agnes (`agnes-2.5-flash`), NVIDIA (`nemotron-3-nano-omni-30b-a3b-reasoning` only; gemma-3-*/starcoder2 404 on chat despite `/models` listing, kimi/minimax timed out — catalog trimmed to the verified entry). BLOCKED by provider quota/credits (keys authenticate, discovery works): Hugging Face and LLM7 return HTTP 402 on all configured keys, Z.AI and OpenCode return HTTP 429 — catalog entries kept, treat as quota-exhausted until provider allowances reset. Client rotation extended to HTTP 402 (with test). Full gates after change: ruff/mypy clean, pytest 24 passed.
- Credential import (2026-12-30): LLM entries from `~/APIKEYS.md` imported into gitignored `.env` (mode 600; non-LLM secrets excluded) — Groq ×1, OpenRouter ×2, NVIDIA ×5, Hugging Face ×2, Z.AI ×2, LLM7 ×1, Agnes ×1, DeepSeek ×1, OpenCode ×2 distinct keys. Settings gained plural per-provider key lists with in-client rotation/cooldown; providers expanded (NVIDIA NIM, Hugging Face, Z.AI, LLM7, Agnes via `https://apihub.agnes-ai.com/v1`, OpenCode Zen, DeepSeek paid-blocked) and catalog updated to live-verified model IDs. Gemini/Cerebras have no valid-format key in `~/APIKEYS.md` (`GOOGLE_AISTUDIO_SERVICE` is a 22-char service token) and remain unconfigured. Live verification executed: `evolve models list --live` authenticated to Groq/OpenRouter/NVIDIA/Hugging Face/Z.AI/LLM7/Agnes/OpenCode/DeepSeek with policy-allowed counts groq 3, openrouter 18, nvidia 3, huggingface 1, zai 2, llm7 2, agnes 1, opencode 4, deepseek 0 (paid-blocked as intended); one real Groq chat completion returned expected content at $0 verified-free cost. Policy refined: curated free-tier entries win over list pricing for free-quota providers; OpenRouter pricing remains authoritative. Two bugs found and fixed via live evidence: discovery merge ignoring curated entries when pricing present, and DeepSeek merge force-marking free.
- Free-model specialization (this change), executed locally 2026-12-30: baseline before edits was pytest 2 passed, mypy clean, with 2 pre-existing Ruff errors in `migrations/versions/0001_initial.py` (import style only; fixed). After edits: `uv run ruff check .` clean, `uv run ruff format --check .` clean (33 files), `uv run mypy src` clean (17 files), `uv run pytest -q` 18 passed. Manual checks: `uv run evolve models list` shows free-only policy and catalog; `GET /api/v1/models` returned 200 with correct configured flags and no key leakage. PostgreSQL migration and CI remain unverified.
- GitHub Actions was triggered by pushes to main. Runs for commits 307e65c and dd4afd8 failed; the run for 9c75fac was cancelled; the run for ff5ea9d also failed.
- The GitHub connector returned no job steps and could not retrieve the failed job logs. The cause is therefore unknown; do not assume a source-level failure or a runner/infrastructure failure.
- A local clone could not be performed in the current execution environment because outbound DNS resolution for github.com was unavailable. No local pytest, Ruff, mypy or PostgreSQL migration result is claimed.
- The Alembic Mako template placeholder escaping was corrected in commit ff5ea9d. The newest commit still requires CI verification.

## Next actionable task: M0 verification and CI diagnosis
1. Clone the repository into a clean Python 3.12+ environment with network access.
2. Run uv sync --extra dev and commit the generated uv.lock after reviewing it.
3. Start PostgreSQL with docker compose up -d postgres.
4. Run uv run alembic upgrade head and verify the runtime_metadata table.
5. Run uv run ruff check ., uv run ruff format --check ., uv run mypy src and uv run pytest.
6. Start the API and verify /health/live and /health/ready.
7. Inspect GitHub Actions job logs for the latest failed run and determine the actual failure cause.
8. Fix verified defects, rerun all checks and update this file with exact evidence.
9. Perform an independent review of configuration, migrations, readiness, shutdown and CI.

## M0 exit criteria
- Clean installation succeeds on the supported baseline.
- PostgreSQL migration succeeds.
- Application starts and shuts down cleanly.
- Health endpoints return correct status.
- Test, lint, format and type checks pass.
- GitHub Actions passes on the supported Python matrix.
- No credentials are committed.
- Independent review has no unresolved critical/high-severity findings.

## Next task after M0 verification: wire the gateway into M1/M2
1. Live smoke checks done: discovery for all configured providers plus chat completions for Groq, OpenRouter, Agnes and NVIDIA (verified catalog entry); Hugging Face/LLM7 (402) and Z.AI/OpenCode (429) are quota-blocked at the provider, and live 429 fallback across providers still needs an observed run once quota allows.
2. Persist the model registry (`Model`/`ModelCall` with usage, `cost_usd`, `verified_free`) when the M1 trace schema lands; cooldown state is currently in-memory per process.
3. Add streaming and tool-call support to the gateway when M2 agent roles need them.
4. Give the SWE-bench agent repository context (file retrieval/inspection tools in the LangGraph loop) — zero-context patch generation resolves ~nothing — and per-repo environment setup for non-pytest/pure-Python repos.

## Known limitations
- No engineering agent execution loop (the free-model gateway exists but nothing calls it yet outside `/api/v1/models` and the CLI).
- Gateway has no streaming, tool calling, embeddings, or persistent registry; catalog free-tier entries are curated and can go stale — verify with `--live`.
- No task scheduler or worker pool.
- No production trace collector, signal miner or replay engine.
- No capability generation or autonomous deployment.
- No browser, terminal or repository tool layer.

These are later milestones, not features to imply are implemented.
