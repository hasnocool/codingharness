# E003: Error Recovery Hints

**Papers**: 
- Same Error, Different Recovery: How Delivery Changes LLM Agent Behavior (2611.11581)
- Retry, Switch, or Abstain? Learning Strategy-Aware Tool-Use Policies (2608.11977)

**Hypothesis**: Adding recovery hints to tool error messages (e.g., "this error is transient, retry" vs "this error is permanent, switch approach" vs "this error requires abstention") improves agent recovery success. The papers showed that error *presentation* changes recovery behavior.

**Current state**: Evolve returns raw error messages from tools. No guidance on whether to retry, switch, or abstain.

**Candidate change**: Classify tool errors and add recovery hints:
- **Transient errors** (timeout, network, rate limit): "This error is transient. Retry the same action."
- **Permanent errors** (file not found, syntax error, permission denied): "This error is permanent. Switch approach: try a different file, method, or tool."
- **Recoverable errors** (partial failure, ambiguous state): "This error may be recoverable. Check current state before retrying."

**Evaluation**:
- Dataset: SWE-bench_Lite sympy instances (10 instances)
- Metric: Resolve rate, tool call success rate after error, retry efficiency
- Trials: 3 per instance
- Decision: Keep if resolve rate improves by ≥10% OR post-error success rate improves by ≥15% with p < 0.05

**Implementation plan**:
1. Add `classify_error()` and `add_recovery_hint()` to `src/evolve/bench/agent.py`
2. Wrap tool error returns with classification + hint
3. Run baseline and candidate on 10 instances × 3 trials
4. Compare and decide

**Status**: TODO
