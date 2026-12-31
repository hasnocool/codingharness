# Project Evolve Roadmap

## M0 — Executable foundation
Python package, validated configuration, FastAPI lifecycle, health endpoints, async database engine, Alembic migration, structured logs, tests, CI and operating documentation.

Exit: clean installation, PostgreSQL migration, API startup/shutdown and quality checks verified.

## M1 — Trace infrastructure
Canonical event envelope, schema versioning, correlated spans, async recorder, durable ingestion, redaction, raw archive, normalized event records and trace query/export APIs.

Exit: reconstruct a real agent session from correlated trace events without persisting secrets.

## M2 — Basic engineering runtime
Provider-independent model interface over hosted free tiers only (zero-cost policy, curated catalog, fallback routing — landed early with the `evolve.providers` gateway), model registry, task intake, acceptance criteria, repository reconnaissance, context assembly, terminal/filesystem/Git/test tools, planner, executor, reviewer, verifier and recovery.

Exit: complete a real repository task with reproducible verification and complete traces.

## M3 — Multi-agent orchestration
Durable task state machine, bounded worker pool, dependency-aware scheduling, work stealing, isolated Git worktrees, leases, checkpoints, cancellation and orphan recovery.

Exit: concurrent subtasks survive worker failure and integrate without shared-worktree corruption.

## M4 — Trace intelligence
Continuous signal detection, scheduled clustering, user-correction detection, successful trajectory mining, evidence-linked root-cause diagnosis and confidence/impact scoring.

Exit: detect known injected patterns and explain evidence without treating model inference as fact.

## M5 — Capability factory
Skill, workflow, tool and evaluator generators; manifest validation; provenance; candidate registry; dependency resolution; static checks and permission analysis.

Exit: generate versioned capabilities that are reviewable and executable in isolation.

## M6 — Evaluation laboratory
Task replay manifests, environment snapshots, development/validation/held-out datasets, baseline comparison, regression/security checks and cost/latency measurements.

Exit: reliably distinguish intentionally improved from degraded candidates.

## M7 — Autonomous evolution
Candidate worktrees, autonomous experiment loops, protected release gates, canary deployment, monitoring and rollback.

Exit: autonomously promote an eligible candidate and roll it back after an injected canary regression.

## M8 — User experience
Python TUI, web workspace, project/task/session navigation, live agent activity, trace explorer, signal browser and capability/evaluation/deployment dashboards.

Exit: usable end-to-end engineering workspace.

## M9 — Distributed execution
Remote worker registration, resource-aware scheduling, leases, task recovery, distributed trace correlation and machine-level monitoring.

Exit: execute engineering and evaluation workloads across replaceable machines with recoverable failures.

## Prioritization rules
1. Trace correctness and security precede automated learning.
2. Evaluation precedes autonomous promotion.
3. Durable state precedes high parallelism.
4. Basic single-agent execution precedes complex multi-agent workflows.
5. Operational evidence precedes production-readiness claims.
