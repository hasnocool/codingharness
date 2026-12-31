# E002: Action-Level Test-Time Compute (Mid-Harness)

**Paper**: Mid-Harness: Scaling Actions Between Model and Harness for Terminal Agents (2609.39982)

**Hypothesis**: Allocating test-time compute at the model-harness boundary (verifying/reranking actions before execution) improves trajectory success. The paper showed +18 pp with a frontier verifier on terminal tasks.

**Current state**: Evolve executes actions immediately after the model emits them. No verification or reranking step.

**Candidate change**: Add a lightweight verification step before executing WRITE/BASH actions:
- For WRITE: check that the old_string exists in the file, the new content is syntactically valid (Python AST parse), and the edit doesn't break obvious invariants
- For BASH: check against a denylist (already exists) + optional "will this command likely succeed?" heuristic
- If verification fails, feed the error back to the model without executing

**Evaluation**:
- Dataset: SWE-bench_Lite sympy instances (10 instances)
- Metric: Resolve rate, tool call success rate, wasted actions (blocked by verifier)
- Trials: 3 per instance
- Decision: Keep if resolve rate improves by ≥10% OR tool success rate improves by ≥15% with p < 0.05

**Implementation plan**:
1. Add `verify_action()` function to `src/evolve/bench/agent.py`
2. Call it before dispatch_action for WRITE/BASH
3. Run baseline and candidate on 10 instances × 3 trials
4. Compare and decide

**Status**: TODO
