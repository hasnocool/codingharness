# E001: Agent-Computer Interface (ACI) Tools

**Paper**: SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering (2405.15793)

**Hypothesis**: Purpose-built file viewer, grep, and edit interfaces outperform raw BASH for code inspection and modification. The ACI paper showed that redesigning the agent-computer interface alone can substantially improve performance under a fixed base model.

**Current state**: Evolve has READ/SEARCH/LIST/WRITE/BASH tools. READ has line ranges, WRITE applies whole-file blocks via git diff. BASH is raw shell.

**Candidate change**: Replace raw BASH for common operations with structured tools:
- `VIEW file` — bounded file viewer with line numbers (like SWE-agent's viewer)
- `GREP pattern` — full-directory string search with succinct match listing
- `EDIT file` — structured edit with old/new string replacement (like OpenHands' str_replace_editor)

**Evaluation**:
- Dataset: SWE-bench_Lite sympy instances (10 instances)
- Metric: Resolve rate, tool call success rate, tokens per resolve
- Trials: 3 per instance (stochastic model behavior)
- Decision: Keep if resolve rate improves by ≥10% with p < 0.05

**Implementation plan**:
1. Add VIEW/GREP/EDIT tools to `src/evolve/bench/agent.py`
2. Update prompt to encourage structured tools over BASH for code work
3. Run baseline (current tools) on 10 instances × 3 trials
4. Run candidate (new tools) on same instances × 3 trials
5. Compare and decide

**Status**: TODO
