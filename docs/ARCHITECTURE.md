# Project Evolve Architecture

## Product definition
Project Evolve is a Python-first autonomous software engineering harness with a trace-driven evolution system. The engineering runtime completes user tasks; the evolution runtime analyzes how work was performed and develops validated improvements to the harness.

The core loop is: receive a task; inspect and plan; execute through bounded, permissioned agents/tools; verify acceptance criteria; capture traces; mine recurring failures and successful patterns; diagnose likely causes; generate an isolated candidate; replay historical tasks and run regression/security/performance tests; canary and promote only when protected gates pass; monitor and roll back regressions.

## Architectural style
Start as a modular monolith with explicit domain boundaries and independently runnable process roles. Do not split into networked microservices until load, deployment or fault-isolation requirements justify it.

API, orchestrator, engineering workers, trace processors, evaluation workers and evolution manager must be independently restartable. They share durable state through PostgreSQL and persisted records/events, not process-local object references.

## Logical domains
- Interface/API: HTTP, WebSocket, CLI, TUI and web; long-running work is outside request lifecycle.
- Runtime: agent execution, context assembly, planning, tool invocation, review, verification and recovery. First consumer: a LangGraph draft/critique loop over a LangChain chat-model adapter that delegates to the model gateway (`evolve.agent`), keeping LangChain/LangGraph above — never bypassing — the zero-cost policy.
- Orchestration: task state machines, dependency graphs, bounded worker pools, scheduling, leases, checkpoints, cancellation and recovery.
- Model infrastructure: hosted free-tier provider adapters (one OpenAI-compatible client for Groq, OpenRouter, Gemini, Cerebras, NVIDIA NIM, Hugging Face, Z.AI, LLM7, Agnes and OpenCode Zen; DeepSeek is credentialled but paid-blocked), a curated free-model catalog, per-provider key rotation with cooldowns, a zero-cost policy that blocks paid/unverified models before any request, routing with fallback and rate-limit cooldowns, and measured performance profiles. Local/self-hosted models are out of scope.
- Tool infrastructure: permissioned filesystem, terminal, Git, browser, editor and test adapters.
- Trace intelligence: messages, model calls, tool operations, process output, filesystem/Git changes, task transitions and verification evidence.
- Capability management: versioned skills, tools, workflows, memory, policies and evaluators.
- Evaluation/evolution: candidates, replay, held-out evaluations, promotion gates, canary deployment and rollback.
- Persistence/security: PostgreSQL source of truth, Alembic migrations, external secrets and immutable evidence.

## Process topology
Initial roles: evolve-api, evolve-orchestrator, evolve-worker, evolve-trace-worker, evolve-evaluation-worker and evolve-evolution-manager. The first release may run several roles in one local process, while keeping lifecycle boundaries explicit.

## Task state machine
Primary path: SUBMITTED -> ANALYZING -> PLANNING -> READY -> EXECUTING -> REVIEWING -> VERIFYING -> COMPLETED.
Exceptional states: WAITING_FOR_RESOURCE, WAITING_FOR_APPROVAL, PAUSED, RECOVERING, FAILED, CANCELLED and QUARANTINED. Transitions are validated and persisted. A final assistant message alone cannot mark a task complete.

## Learning modes
Continuous mode detects explicit corrections/errors and performs low-cost extraction during operation. Scheduled mode clusters historical evidence, identifies recurring patterns, diagnoses root causes and evaluates proposals. Continuous analysis never mutates an in-flight task's capabilities.

## Candidate lifecycle
PROPOSED -> GENERATED -> STATIC_CHECKS -> REPLAY -> REGRESSION -> SECURITY_REVIEW -> CANARY -> PROMOTED. Candidates may instead become REJECTED, QUARANTINED or ROLLED_BACK. Every candidate records evidence, hypothesis, component, baseline, dataset version, results, deployment version and rollback parent.

## Deployment topology
Begin local-first with PostgreSQL and worker processes. Remote machines join as replaceable workers with health checks, leases and capability/resource advertisements. Keep one authoritative database; do not introduce multi-writer synchronization.

## Architectural constraints
Async-first I/O, bounded concurrency, process isolation for CPU-heavy/untrusted work, durable state, append-only raw traces, provenance-linked inference, protected evaluator/security policy, versioned deployments and measured improvement.
