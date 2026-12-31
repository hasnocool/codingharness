# Project Evolve Technical Specification

## Scope
This specification defines the target platform and the first implementation boundary. M0 implements typed configuration, application lifecycle, health endpoints, async database connectivity, schema migration, logging, tests and CI. Later milestones implement the engineering runtime and learning system.

## Runtime and packaging
- Python baseline: 3.12 and newer supported interpreters.
- Packaging/environments: uv; build backend: Hatchling.
- API: FastAPI and Pydantic.
- Persistence: SQLAlchemy 2.x async; PostgreSQL for shared/production state; SQLite for isolated tests.
- Migrations: Alembic.
- Logging: structlog.
- Instrumentation: OpenTelemetry API/SDK; OTLP exporters when configured.
- CLI: Typer.
- Tests: pytest, pytest-asyncio and HTTPX.
- Quality: Ruff and mypy.

Dependencies must be pinned by a committed lockfile after the first clean dependency resolution. Version ranges are compatibility policy, not a substitute for a deployment lockfile.

## Async execution contract
Use async-native clients for network/database I/O. Subprocesses use asyncio.create_subprocess_exec with bounded output and explicit timeouts. File operations on hot event-loop paths use async libraries or bounded thread offloading. CPU-heavy parsing, indexing and evaluation use bounded process workers.

Use structured concurrency, bounded queues/semaphores, cancellation propagation, deadlines, retry budgets and backpressure. Never create unbounded background tasks or retry indefinitely.

## Configuration
Configuration is environment-first and validated at startup. EVOLVE_ is the environment prefix. .env is local development only and must not be committed. Secret settings use secret-aware types and are excluded from logs/config dumps.

Settings cover environment, service identity, bind address, log level, database URL/timeout, worker concurrency, operation timeouts, trace export, hosted free-tier model provider keys and model policy (`EVOLVE_MODEL_*`, see Model routing), and security/learning policy.

## Persistence
PostgreSQL is authoritative for organizations, users, projects, tasks, sessions, agents/workers, models, normalized traces, signals, diagnoses, capabilities, evaluations, deployments, checkpoints and audit events.

Raw trace payloads and large artifacts are stored separately from relational metadata. Stable IDs and content hashes link data. Alembic owns schema changes. The initial migration creates only runtime_metadata as a migrated baseline; domain tables are introduced by their owning milestones.

## Trace contract
Each event includes schema_version, event_id, organization_id, project_id, task_id, session_id, trace_id, optional span_id/parent_span_id, event_type, UTC timestamp, actor, harness_version, active capability versions, provider/model/tool identity when relevant, duration/outcome, payload reference or redacted payload, and provenance metadata.

Event categories: user/assistant messages, model request/response, tool invocation/result/error, subprocess operations, filesystem/Git changes, delegation/handoff, task transitions/checkpoints, test/build/review results, user corrections and completion evidence.

Raw events are append-only. Normalization, redaction status, classification and model-derived diagnoses are separate records.

## Agent execution
Tasks have immutable requirements and acceptance criteria. Planning produces dependency-aware steps with explicit inputs, outputs, risk and verification requirements. Agents run with scoped tools and isolated workspaces. Concurrent source modifications use separate Git worktrees and are integrated through review.

Initial roles: architect, researcher, implementer, debugger, reviewer, tester and evolution researcher. Roles are configurations over shared runtime contracts.

LangChain/LangGraph integration (`evolve.agent`, branch `feat/langchain-langgraph-agent`): `EvolveFreeChatModel` is a LangChain `BaseChatModel` that delegates every generation to `FreeModelRouter` — LangChain sits above the gateway, never replacing it, so zero-cost policy, key rotation and fallback apply to all LangChain calls (no vendor LangChain SDKs). Its first LangGraph consumer is a bounded draft -> critique loop (`graph.py`): draft node, strict-reviewer critique node replying PASS/FAIL, conditional edge back to draft with the critique attached, always terminating at `max_rounds`. Runnable via `evolve agent "task" [--model-ref provider:model_id] [--max-rounds N]`.

## Model routing
Evolve is specialized to **hosted free tiers only**. One async OpenAI-compatible adapter (`evolve.providers.client`) serves Groq, OpenRouter, Google Gemini, Cerebras, NVIDIA NIM, Hugging Face, Z.AI, LLM7, Agnes and OpenCode Zen (DeepSeek is registered but paid-blocked); there are no vendor SDKs and no local/self-hosted model support. Multiple keys per provider (`EVOLVE_<PROVIDER>_API_KEYS` JSON lists, plus legacy singular keys) rotate inside the client: a key returning 429/401/403 is cooled down and the next key is tried. A zero-cost policy (`evolve.providers.policy`) runs before every request and admits a model only when it is verified free: for OpenRouter, provider-reported pricing of exactly $0 or a `:free` model (pricing is authoritative there); for other providers, a curated free-tier catalog entry (which wins over list pricing reported by free-quota providers such as Groq) or provider-reported $0 pricing. Paid models (known price > $0, non-curated) and pricing-unverified models raise `PaidModelBlockedError` and are never contacted. The single override `EVOLVE_MODEL_ALLOW_PAID_MODELS=true` admits them with a warning log per request. Separately, only quota-backed providers are usable by default: `EVOLVE_MODEL_ALLOWED_PROVIDERS` defaults to `["openrouter", "nvidia"]` (empty disables the restriction); models from non-allowlisted providers are blocked before any request even if curated-free and even under the paid override, and default routing only considers allowlisted providers.

The router (`evolve.providers.router`) tries candidates in preference/catalog order, falls back on rate-limit/unavailability/timeout/auth failures, cools failed models down in memory, bounds concurrency with a semaphore and attempts with `EVOLVE_MODEL_MAX_FALLBACK_ATTEMPTS`, and propagates cancellation. Registry records include tested capabilities, context limits, availability, rate limits, latency, tool-call reliability and cost. Free-tier status changes without notice: recheck with `evolve models list --live` (live `/models` discovery, including OpenRouter pricing) before trusting catalog entries. Routing decisions and outcomes — provider, model, tokens, cost, verified-free flag, latency — are logged/traced; API keys are never logged.

Implemented routes: `GET /api/v1/models` (catalog, configured-provider presence, policy mode; no provider calls, no key values) and `evolve models list [--live]`.

## Tool execution and sandboxing
Tools declare schemas, permissions, timeouts, side effects and resource limits. Outputs are untrusted. Commands execute without shell interpolation by default. Repository modifications occur in scoped worktrees. Browser sessions, credentials and filesystem roots are isolated by project/task. Tool invocations create trace spans.

## Signal and diagnosis model
Signals are typed observations with evidence references, confidence, recurrence, impact and affected component. Initial taxonomy:
- SIG-001 user correction
- SIG-002 repeated failure
- SIG-003 tool misuse
- SIG-004 context deficiency
- SIG-005 planning deficiency
- SIG-006 verification omission
- SIG-007 inefficient execution
- SIG-008 delegation failure
- SIG-009 recovery failure
- SIG-010 successful workflow
- SIG-011 model weakness
- SIG-012 memory deficiency
- SIG-013 regression
- SIG-014 skill deficiency
- SIG-015 environment deficiency

Diagnosis records separate observations from hypotheses and cite supporting events. A signal does not authorize a code or policy change by itself.

## Capability model
Capabilities are typed and versioned: skills, tools, workflows, memory entries, policies and evaluators. Each version has an immutable manifest, content hash, dependencies, permission declaration, source provenance and evaluation history. Candidate capabilities are not loaded into production before validation.

A skill package may contain SKILL.md, manifest.yaml, references, examples, scripts, activation evaluations and regression cases.

## Evaluation
Evaluation runs in isolated, reproducible workspaces. A replay manifest records source revision, task specification, acceptance criteria, harness version, model/provider, capability versions, tool configuration, dependency lock, environment and dataset version.

Use development, validation and held-out regression datasets. For nondeterministic models, run repeated trials where practical and compare distributions. Enforce correctness and safety constraints before efficiency. Protect evaluator code and baseline datasets from candidate modification.

## Evolution and deployment
The evolution manager owns candidate state, branch/worktree isolation, static analysis, tests, replay, security checks, canary rollout, monitoring and rollback. Candidates cannot change their own evaluator, release gates, permission policy, credential access or rollback records.

Autonomous promotion is allowed only for eligible change classes after mandatory gates pass. Permission expansion, secret-policy changes and removal of security controls require out-of-band authorization.

## API contract
M0 routes: GET /health/live and GET /health/ready. Also implemented: GET /api/v1/models (free-tier catalog and policy status).
Planned namespaces: /api/v1/projects, /tasks, /sessions, /traces, /signals, /improvements, /capabilities, /evaluations and /evolution.

Long-running task submission returns an identifier; progress is delivered through persisted events and WebSocket subscriptions.

## Compatibility and versioning
Public API schemas, trace schemas, capability manifests and database migrations are versioned independently. Breaking trace changes require a compatibility reader or explicit migration. Every task records its harness and active capability versions.
