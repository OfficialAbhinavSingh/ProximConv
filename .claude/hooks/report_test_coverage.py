#!/usr/bin/env python3
"""
PostToolUse hook — Bash(pytest*).

After pytest runs, checks if a .coverage file was generated and prints a
concise per-module coverage summary, highlighting modules below 70% coverage.

Input (stdin): JSON with tool_response containing pytest exit code and output.
"""
import json
import subprocess
import sys
from pathlib import Path

COVERAGE_THRESHOLD = 70  # percent


def get_coverage_report() -> str | None:
    coverage_file = Path(
        "/mnt/c/Users/ishua/OneDrive/Desktop/Proxim-Agents/.coverage"
    )
    if not coverage_file.exists():
        return None

    result = subprocess.run(
        ["python3", "-m", "coverage", "report", "--skip-covered", "--precision=1"],
        capture_output=True, text=True,
        cwd="/mnt/c/Users/ishua/OneDrive/Desktop/Proxim-Agents",
    )
    if result.returncode != 0:
        return None
    return result.stdout


def parse_low_coverage(report: str) -> list[tuple[str, float]]:
    """Return modules with coverage below threshold."""
    low = []
    for line in report.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[-1].endswith("%"):
            try:
                pct = float(parts[-1].rstrip("%"))
                module = parts[0]
                if pct < COVERAGE_THRESHOLD and module not in ("TOTAL", "Name"):
                    low.append((module, pct))
            except ValueError:
                pass
    return low


def main():
    try:
        payload = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    # Check if pytest actually ran
    tool_response = payload.get("tool_response", {})
    output = tool_response.get("output", "")
    if "passed" not in output and "failed" not in output and "error" not in output.lower():
        sys.exit(0)

    report = get_coverage_report()
    if not report:
        print("\n[coverage] No .coverage file found. Run pytest with --cov=. for coverage.")
        sys.exit(0)

    low_coverage = parse_low_coverage(report)

    print("\n--- Test Coverage Report ---")
    if low_coverage:
        print(f"Modules below {COVERAGE_THRESHOLD}% coverage:")
        for module, pct in sorted(low_coverage, key=lambda x: x[1]):
            bar = "#" * int(pct / 5) + "-" * (20 - int(pct / 5))
            print(f"  {module:<45} [{bar}] {pct:.1f}%")
        print(f"\nCritical paths to cover: adaption/, compliance/, pipeline/")
    else:
        print(f"All tracked modules are above {COVERAGE_THRESHOLD}% coverage.")

    # Print the TOTAL line from the report
    for line in report.splitlines():
        if line.startswith("TOTAL"):
            print(f"\n{line}")
            break

    print("--- End coverage ---\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
