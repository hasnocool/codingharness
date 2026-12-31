# Data Model

## Authority
PostgreSQL is authoritative for shared runtime state. Large payloads and raw artifacts may be stored in an object/file archive with content hashes and database references. DuckDB is an analytical query engine over exported/staged traces, not a transactional authority.

## Core entities
| Entity | Important fields | Purpose |
|---|---|---|
| Organization | id, name, policy_id | Tenant boundary |
| User | id, organization_id, identity_ref | User identity |
| Project | id, organization_id, repository_ref, settings | Repository context |
| Task | id, project_id, status, requirements, acceptance_criteria | Engineering request |
| TaskStep | id, task_id, dependencies, status, result_ref | Planned work |
| Session | id, task_id, agent_id, timestamps | Conversation/execution |
| Agent | id, role, configuration_version | Runtime identity |
| Worker | id, host_id, lease, health | Execution process |
| ModelProvider | id, adapter, endpoint_ref | Provider configuration |
| Model | id, provider_id, capabilities, limits, free_tier_verified, pricing | Model registry (hosted free tiers only by default) |
| ModelCall | id, session_id, model_id, latency, outcome, token usage, cost_usd, verified_free | Inference record |
| TraceEvent | id, trace_id, span_id, event_type, timestamp, payload_ref | Normalized event |
| TraceArtifact | id, event_id, uri, content_hash, classification | Raw payload/artifact |
| ToolCall | id, event_id, tool_id, permission_set, outcome | Tool execution |
| Signal | id, category, confidence, impact, evidence_refs | Observed pattern |
| Diagnosis | id, signal_id, hypothesis, supporting_refs | Root-cause explanation |
| Improvement | id, hypothesis, status, target_component | Candidate change |
| Capability | id, type, name, active_version | Capability identity |
| CapabilityVersion | id, capability_id, version, hash, manifest | Immutable version |
| Evaluation | id, improvement_id, dataset_version, environment_hash | Experiment |
| EvaluationResult | id, evaluation_id, metrics, outcome | Measured result |
| Deployment | id, capability_version_id, previous_version, status | Promotion/canary |
| Checkpoint | id, task_id, state_version, payload_ref | Recovery snapshot |
| AuditEvent | id, actor, action, target, timestamp | Security history |

## Data integrity
- IDs are stable UUIDs; externally visible IDs are not sequential secrets.
- Tenant-owned records carry an organization boundary.
- Task/trace records include project and session correlation.
- Large payloads are addressed by immutable content hash.
- Raw events are append-only; normalized and inferred records are separate.
- Capability versions and evaluation manifests are immutable.
- Foreign keys and uniqueness constraints enforce ownership and version identity.
- Retention/deletion operations create audit records and preserve referential integrity.

## Initial migration
M0 creates only runtime_metadata. Full domain tables are introduced with their owning milestones, rather than creating unused placeholders.
