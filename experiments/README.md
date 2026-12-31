# Evolve Harness Experiments

Evidence-driven evaluation of harness improvements from the research paper collection.

## Policy

Per AGENTS.md "Measurable improvement policy":
- Every change must demonstrate measurable benefit before staying
- Rollback is the default; promotion requires evidence
- Retest apparent wins to rule out noise/lucky passes
- Preserve raw evidence (traces, results, summaries)
- Use repeated trials, not single runs

## Evaluation Protocol

1. **Baseline**: Current harness (v0) on held-out tasks, N trials each
2. **Candidate**: Modified harness (v1) on same tasks, N trials each
3. **Comparison**: Statistical test (paired, repeated measures)
4. **Decision**: Keep if p < 0.05 and effect size > minimum meaningful difference; otherwise rollback

## Experiment Tracker

| ID | Paper | Hypothesis | Status | Result | Decision |
|----|-------|------------|--------|--------|----------|
| E001 | SWE-agent ACI (2405.15793) | Purpose-built file viewer/grep beats raw BASH for code inspection | TODO | - | - |
| E002 | Mid-Harness (2609.39982) | Action-level test-time compute improves patch quality | TODO | - | - |
| E003 | Error recovery hints (2611.11581, 2608.11977) | Recovery hints in tool errors improve retry success | TODO | - | - |
| E004 | Pre-execution checks (2612.48948) | Validating actions before execution reduces errors | TODO | - | - |
| E005 | Skill libraries (2604.04804, 2602.08234) | Reusable skill library improves cross-task performance | TODO | - | - |
| E006 | Execution-grounded verification (2609.09133) | Decoupled Test/Repair agents improve resolve rate | TODO | - | - |
| E007 | Shared context (2606.10662) | Shared context beats centralized orchestration | TODO | - | - |

## Running Experiments

```bash
# Baseline run
uv run evolve bench run <dataset> --out experiments/E001/baseline.jsonl --traces experiments/E001/baseline-traces

# Candidate run (after modification)
uv run evolve bench run <dataset> --out experiments/E001/candidate.jsonl --traces experiments/E001/candidate-traces

# Compare
uv run python experiments/compare.py experiments/E001/baseline.jsonl experiments/E001/candidate.jsonl
```

## Results Storage

Each experiment directory contains:
- `baseline.jsonl` / `candidate.jsonl` — per-instance results
- `baseline-traces/` / `candidate-traces/` — full execution traces
- `summary.json` — aggregated metrics
- `decision.md` — keep/rollback decision with evidence
