# Trace Schema

## Goals
The trace format reconstructs what the harness observed, requested, executed and verified. It supports cross-process correlation, replay provenance and privacy controls.

## Required event envelope
- schema_version: normalized event contract version.
- event_id: globally unique event identifier.
- organization_id, project_id, task_id, session_id.
- trace_id, optional span_id and parent_span_id.
- event_type and UTC timestamp.
- actor identity: user, agent, worker or system.
- harness_version and exact active capability versions.
- provider_id, model_id and tool_id when applicable.
- For model calls: token usage, `cost_usd` (provider-reported or computed; `0` for verified-free), and `verified_free` under the zero-cost policy. Blocked paid/unverified attempts record the policy decision and never become provider requests.
- duration_ms and outcome when applicable.
- payload_ref or redacted structured payload.
- redaction status and content classification.

## Event categories
User/assistant messages; model request/response and usage metadata; tool invocation/result/error; terminal process/output/exit; file access/write and artifact hashes; Git operations; agent delegation and handoff; task transitions/checkpoints; build/test/lint/review results; explicit user correction; task completion and acceptance evidence.

## Causality
Every tool call links to the model response or orchestration decision that caused it. Child spans reference parent spans. Retries receive distinct operation IDs and record prior attempts. Cross-worker events retain trace and task identifiers.

## Evidence versus interpretation
Raw content, normalized events, signals, diagnosis hypotheses and evaluation conclusions are separate records. Generated summaries never replace raw evidence. Diagnoses cite event IDs and state confidence and uncertainty.

## Privacy and redaction
Redact credentials, authorization headers, cookies, private keys and configured sensitive values before persistence or export. Keep payload access separate from operational metadata. Record redaction policy/version without storing original secrets in audit records.

## Replay manifest
A replay records task specification, source revision, repository snapshot, environment/dependency lock, harness release, model/provider configuration, capability versions, tool permissions, dataset version and acceptance criteria. If environment inputs cannot be reconstructed, mark the replay non-equivalent.
