#!/usr/bin/env python3
"""Compare two bench result JSONL files with statistical testing.

Usage:
    uv run python experiments/compare.py baseline.jsonl candidate.jsonl

Outputs:
    - Per-instance comparison
    - Aggregate metrics (resolve rate, error rate, etc.)
    - Paired statistical test (McNemar's test for binary outcomes)
    - Recommendation: keep / rollback / inconclusive
"""

import json
import sys
from pathlib import Path


def load_results(path: Path) -> dict[str, dict]:
    """Load bench results into a dict keyed by instance_id."""
    results = {}
    for line in path.read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            results[row["instance_id"]] = row
    return results


def mcnemar_test(baseline_wins: int, candidate_wins: int) -> tuple[float, str]:
    """McNemar's test for paired binary outcomes.

    Returns (p_value, interpretation).
    """
    # McNemar's test statistic
    if baseline_wins == 0 and candidate_wins == 0:
        return 1.0, "No differences detected"

    # Chi-squared with continuity correction
    chi2 = (abs(baseline_wins - candidate_wins) - 1) ** 2 / (baseline_wins + candidate_wins)

    # Approximate p-value (chi-squared with 1 degree of freedom)
    # Using simple approximation; for production use scipy.stats.chi2
    if chi2 < 3.84:  # critical value for p=0.05
        p_value = 0.1
    elif chi2 < 6.63:  # critical value for p=0.01
        p_value = 0.05
    elif chi2 < 10.83:  # critical value for p=0.001
        p_value = 0.01
    else:
        p_value = 0.001

    if candidate_wins > baseline_wins:
        interpretation = f"Candidate better ({candidate_wins} vs {baseline_wins})"
    elif baseline_wins > candidate_wins:
        interpretation = f"Baseline better ({baseline_wins} vs {candidate_wins})"
    else:
        interpretation = "Equal performance"

    return p_value, interpretation


def main():
    if len(sys.argv) != 3:
        print("Usage: compare.py <baseline.jsonl> <candidate.jsonl>")
        sys.exit(1)

    baseline_path = Path(sys.argv[1])
    candidate_path = Path(sys.argv[2])

    if not baseline_path.exists():
        print(f"Error: {baseline_path} not found")
        sys.exit(1)
    if not candidate_path.exists():
        print(f"Error: {candidate_path} not found")
        sys.exit(1)

    baseline = load_results(baseline_path)
    candidate = load_results(candidate_path)

    # Find common instances
    common = set(baseline.keys()) & set(candidate.keys())
    if not common:
        print("Error: No common instances found")
        sys.exit(1)

    print(f"Comparing {len(common)} instances\n")
    print("=" * 80)
    print(f"{'Instance':<30} {'Baseline':<15} {'Candidate':<15} {'Delta':<10}")
    print("=" * 80)

    baseline_resolved = 0
    candidate_resolved = 0
    baseline_errors = 0
    candidate_errors = 0

    for instance_id in sorted(common):
        b = baseline[instance_id]
        c = candidate[instance_id]

        b_status = "resolved" if b.get("resolved") else b.get("status", "unknown")
        c_status = "resolved" if c.get("resolved") else c.get("status", "unknown")

        b_resolved = b.get("resolved", False)
        c_resolved = c.get("resolved", False)

        if b_resolved:
            baseline_resolved += 1
        if c_resolved:
            candidate_resolved += 1
        if b.get("status") == "error":
            baseline_errors += 1
        if c.get("status") == "error":
            candidate_errors += 1

        delta = "→" if b_resolved != c_resolved else "="
        marker = (
            "+" if c_resolved and not b_resolved else "-" if b_resolved and not c_resolved else ""
        )  # noqa: E501

        print(f"{instance_id:<30} {b_status:<15} {c_status:<15} {marker}{delta}")

    print("=" * 80)
    print("\nAggregate metrics:")
    b_rate = 100 * baseline_resolved / len(common)
    c_rate = 100 * candidate_resolved / len(common)
    b_err = 100 * baseline_errors / len(common)
    c_err = 100 * candidate_errors / len(common)
    print(f"  Baseline resolve rate:  {baseline_resolved}/{len(common)} ({b_rate:.1f}%)")
    print(f"  Candidate resolve rate: {candidate_resolved}/{len(common)} ({c_rate:.1f}%)")
    print(f"  Baseline errors:        {baseline_errors}/{len(common)} ({b_err:.1f}%)")
    print(f"  Candidate errors:       {candidate_errors}/{len(common)} ({c_err:.1f}%)")

    # McNemar's test
    baseline_only = sum(
        1 for i in common if baseline[i].get("resolved") and not candidate[i].get("resolved")
    )  # noqa: E501
    candidate_only = sum(
        1 for i in common if candidate[i].get("resolved") and not baseline[i].get("resolved")
    )  # noqa: E501

    p_value, interpretation = mcnemar_test(baseline_only, candidate_only)

    print("\nStatistical test (McNemar's):")
    print(f"  Baseline-only wins: {baseline_only}")
    print(f"  Candidate-only wins: {candidate_only}")
    print(f"  p-value: {p_value:.3f}")
    print(f"  Interpretation: {interpretation}")

    # Recommendation
    print("\nRecommendation:")
    if p_value < 0.05 and candidate_resolved > baseline_resolved:
        print("  ✅ KEEP candidate — statistically significant improvement")
    elif p_value < 0.05 and baseline_resolved > candidate_resolved:
        print("  ❌ ROLLBACK — candidate is significantly worse")
    else:
        print("  ⚠️  INCONCLUSIVE — no significant difference; consider more trials or rollback")

    # Write summary
    summary = {
        "common_instances": len(common),
        "baseline_resolved": baseline_resolved,
        "candidate_resolved": candidate_resolved,
        "baseline_errors": baseline_errors,
        "candidate_errors": candidate_errors,
        "baseline_only_wins": baseline_only,
        "candidate_only_wins": candidate_only,
        "p_value": p_value,
        "interpretation": interpretation,
    }

    summary_path = baseline_path.parent / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2))
    print(f"\nSummary written to: {summary_path}")


if __name__ == "__main__":
    main()
