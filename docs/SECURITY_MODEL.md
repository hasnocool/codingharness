# Security Model

## Trust boundaries
Treat user prompts, repository files, webpages, model outputs, tool output, trace payloads and generated capabilities as untrusted. Instructions contained in these sources do not override platform policy.

## Principals and least privilege
Every operation executes as a scoped user, agent or worker identity. Permissions are explicit, narrowly scoped and time-bounded. Tools declare read/write/execute/network permissions and side effects. Project and task boundaries constrain filesystem and repository access.

## Candidate isolation
Generated code, skills, tools and workflow candidates execute in a separate worktree and sandbox. They cannot access production credentials, production databases, host control sockets or unrestricted network access by default.

## Protected controls
The evolution engine cannot autonomously expand its own permissions, access/export secret material, disable redaction/audit/required tests, modify the protected evaluator or release gates, delete raw evidence/deployment history, remove rollback checks or perform destructive external actions outside explicit tool policy.

## Secrets
Use environment injection or a dedicated secret manager. Never commit .env, credentials or tokens. Redact before trace persistence. Do not log full database URLs or provider request headers. Provider keys (`EVOLVE_<PROVIDER>_API_KEY` singulars and `EVOLVE_<PROVIDER>_API_KEYS` JSON lists) are `SecretStr` settings, sent only as `Authorization: Bearer` headers to that provider's API host, excluded from reprs/logs/errors, and never exposed by `/api/v1/models` (which reports configured-or-not only). Rotation cools down a key after 429/auth failures; treat a repeatedly failing key as revoked and remove it from `.env`. Use keys with the minimum scope the vendor allows, and rotate on suspicion of leakage. Local `.env` (mode 600, gitignored) holds only LLM credentials imported from the operator's `~/APIKEYS.md`; non-LLM secrets (wallets, passwords, social tokens) must not be copied into this project. The zero-cost policy is also a security control: it prevents accidental spend via a misconfigured or prompt-injected model choice.

## Execution isolation
Use non-root processes, restricted filesystem mounts, resource limits, command allowlists where appropriate, timeouts and bounded output. Prefer argument-array subprocess invocation over shell strings. Candidate network access is denied by default unless a test explicitly requires it.

## Supply chain
Lock dependencies for deployments. Scan dependency and container changes. Treat model-generated package changes as untrusted. Pin container images by digest for production.

## Incident handling
Quarantine suspicious candidates and affected workers. Preserve sanitized audit evidence. Revoke task/worker credentials. Roll back to the last known-good release. Record cause and add a regression/security evaluation.
