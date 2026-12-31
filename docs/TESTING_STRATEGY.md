# Testing Strategy

## Test layers
- Unit: pure functions, validators, state transitions, signal rules, redaction and scoring.
- Contract: model-provider, tool, trace-event, capability-manifest and API contracts.
- Integration: database transactions, migrations, event delivery, API lifecycle and worker coordination.
- Runtime: real subprocesses and local repositories for cancellation, timeouts, file changes, Git worktrees, output limits and cleanup.
- Evaluation: isolated replay of versioned engineering tasks using development, validation and held-out datasets.
- Security: path traversal, prompt injection boundaries, credential redaction, permission enforcement, sandboxing, candidate tampering and evaluator protection.
- Zero-cost policy: paid/unverified models are rejected before any HTTP call (mock-transport call-count assertions), paid override admits with warning, fallback/cooldown across providers, and provider keys never appear in responses, logs or errors.
- End-to-end: real task, tool execution, verification, trace capture, injected signal, candidate generation, replay and promotion/rollback.

## Quality gates
Ruff lint/format, mypy, pytest unit/integration suites, PostgreSQL migration tests, API liveness/readiness, dependency scanning and secret scanning.

No test may be reported as passing without executing its assertion path.

## Evaluation integrity
- Evaluator baseline is protected and versioned.
- Candidate code cannot change datasets or result records.
- Use repeated trials for stochastic model behavior where practical.
- Evaluate correctness and safety as hard constraints before efficiency.
- Store raw outputs, metrics, environment hashes and failure classifications.
- Prevent leakage between tuning and held-out evaluation data.

## Completion evidence
Each task report records exact commands, environment, exit codes, test counts and untested areas. Update NEXT_TASK.md after every task.
