# Operations

## Prerequisites
Python 3.12+, uv, Docker Compose for PostgreSQL and Git.

## Local setup
1. Run uv sync --extra dev.
2. Copy .env.example to .env and review local settings.
3. Start PostgreSQL with docker compose up -d postgres.
4. Apply migrations with uv run alembic upgrade head.
5. Start the API with uv run evolve serve.

The API binds to 127.0.0.1:8000 by default. Do not expose the development server publicly.

## Environment variables
| Variable | Default | Meaning |
|---|---|---|
| EVOLVE_ENVIRONMENT | development | Runtime environment |
| EVOLVE_LOG_LEVEL | INFO | Structured log level |
| EVOLVE_HOST | 127.0.0.1 | API bind host |
| EVOLVE_PORT | 8000 | API bind port |
| EVOLVE_DATABASE_URL | local PostgreSQL URL | SQLAlchemy async URL |
| EVOLVE_DATABASE_ECHO | false | SQL statement logging |
| EVOLVE_DATABASE_CONNECT_TIMEOUT_SECONDS | 5 | Connection timeout |
| EVOLVE_MODEL_ALLOW_PAID_MODELS | false | Allow paid/unverified models (logs a warning per non-free request) |
| EVOLVE_MODEL_ALLOWED_PROVIDERS | ["openrouter", "nvidia"] | Quota-backed provider allowlist (JSON list; empty = all). Models from other providers are blocked even if free/paid-override |
| EVOLVE_MODEL_REQUEST_TIMEOUT_SECONDS | 60 | Per-request provider timeout |
| EVOLVE_MODEL_COOLDOWN_SECONDS | 60 | Fallback cooldown after rate-limit/failure |
| EVOLVE_MODEL_MAX_FALLBACK_ATTEMPTS | 3 | Max candidate models tried per request |
| EVOLVE_MODEL_MAX_CONCURRENT_REQUESTS | 4 | Bounded concurrent provider requests |
| EVOLVE_MODEL_PREFERENCES | [] | JSON list of `provider:model_id` refs, tried first |
| EVOLVE_GROQ_API_KEY / EVOLVE_OPENROUTER_API_KEY / EVOLVE_GEMINI_API_KEY / EVOLVE_CEREBRAS_API_KEY | unset | Singular hosted free-tier keys (back-compat) |
| EVOLVE_<PROVIDER>_API_KEYS (groq, openrouter, gemini, cerebras, nvidia, huggingface, zai, llm7, agnes, deepseek, opencode) | [] | JSON lists of keys per provider; the gateway rotates across them, cooling down keys that return 429/auth errors |

## Free-tier models
Evolve uses hosted free tiers only (Groq, OpenRouter `:free`, Gemini free tier, Cerebras, NVIDIA NIM, Hugging Face, Z.AI, LLM7, Agnes, OpenCode Zen free models). Paid or pricing-unverified models are blocked before any request unless `EVOLVE_MODEL_ALLOW_PAID_MODELS=true`; DeepSeek keys are configured but its models are paid-blocked by default. Inspect the catalog and policy with `uv run evolve models list`, verify live free status/pricing with `uv run evolve models list --live`, or call `GET /api/v1/models` (reports key presence only, never key values, and makes no provider calls). With no keys configured the service still runs; model calls fail with a configuration error instead of spending. Free tiers and model ids change without notice — re-verify before relying on catalog entries, and expect rate limits (the router falls back and cools down automatically).

Local `.env` credentials were imported from the operator's `~/APIKEYS.md` (LLM entries only; non-LLM secrets such as wallets/passwords were excluded). Gemini and Cerebras had no valid-format key in that file (`GOOGLE_AISTUDIO_SERVICE` is a 22-char service token, not a Gemini API key) and remain unconfigured until real keys are provided. When rotating keys in `~/APIKEYS.md`, re-import or edit `.env` (mode 600, gitignored) accordingly.

Local Compose credentials are development-only. Replace them and use a secret manager before deployment.

## Benchmarking (SWE-bench) and tracing

```bash
uv sync --extra dev --extra bench
uv run evolve bench list princeton-nlp/SWE-bench_Lite --limit 5
uv run evolve bench run princeton-nlp/SWE-bench_Lite --limit 5 --out bench-results.jsonl
uv run evolve bench run <instances.jsonl> --instance <instance_id>  # local SWE-bench-format file
```

Each instance runs in a detached git worktree at `base_commit`: an agentic loop (bounded `READ`/`READ`-with-line-range/`SEARCH`/`LIST`/`WRITE`/`BASH` actions, `--agent-steps`, default 8) has the model produce changes — either by writing complete files (captured as a patch via `git diff`, applied in-place; preferred fallback when a diff is malformed) or by emitting a unified-diff block validated with `git apply --check` — the instance `test_patch` is applied, and FAIL_TO_PASS/PASS_TO_PASS tests run via pytest (official Docker evaluation remains a separate step).

`BASH` runs commands as the harness user in the worktree with a 60s timeout and bounded output; a conservative denylist blocks the most catastrophic patterns (`sudo`, `rm -rf /`, `mkfs`, `dd of=/dev/...`, shutdown/reboot, `curl|sh`, fork bombs). **BASH is not a sandbox** — every command is traced (`subprocess` event with `bash_tool` label), but production or untrusted-repo use requires container isolation per the security model. Safety: `--turn-timeout` (default 240s) bounds each model turn — free-tier models can loop to the output cap for many minutes, and per-chunk HTTP timeouts never fire while bytes flow; `EVOLVE_MODEL_MAX_OUTPUT_TOKENS` (default 8192) caps generation length. Results append one JSON row per instance to the results file plus a per-run `summary.json`.

Tracing: set `EVOLVE_TRACE_DIRECTORY` (app) or use bench trace output (default `.evolve/traces/<run_id>/<instance_id>.trace.jsonl`). Events are append-only JSONL with sequence numbers: `model_request` (full messages), `model_response` (content, usage, cost, verified-free), `model_error`, `model_blocked`, `agent_turn` (raw model reply per agent step), `tool_call` (action, argument, result), `agent_turn_timeout`, `subprocess` (git/pytest commands, exit codes, bounded output), `patch_extracted`, `patch_applied`, and bench lifecycle events. Secrets are redacted (configured values + key shapes) and fields are size-bounded before writing. Test execution assumes the cloned repo's Python environment is already importable; non-pytest repos need an instance `test_cmd`.

## Database lifecycle
Run migrations explicitly: uv run alembic upgrade head; inspect with uv run alembic current. Never rely on application startup to create or mutate production schema.

For disposable local SQLite, set EVOLVE_DATABASE_URL to sqlite+aiosqlite:///./.evolve/evolve.db and create the parent directory before starting.

## Run and inspect
Run uv run evolve serve. Probe GET /health/live and GET /health/ready. Liveness reports process state; readiness verifies database connectivity. Readiness does not yet assert future domain subsystems are operational.

## Quality checks
Run uv run ruff check ., uv run ruff format --check ., uv run mypy src and uv run pytest.

## Logging and shutdown
Logs are structured and must not contain secrets. Trace payloads require retention/access policies before production use. The API lifespan disposes its async database engine on shutdown. Future worker roles must stop accepting work, checkpoint/cancel/drain within a grace period, release leases and close clients.
