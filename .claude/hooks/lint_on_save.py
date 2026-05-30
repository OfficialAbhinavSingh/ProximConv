#!/usr/bin/env python3
"""
PostToolUse hook — Write and Edit tools.

Runs ruff linter and mypy type-checker on Python files after they are
written or edited. Non-blocking: prints findings but does not exit 2
(does not prevent the file from being saved).

Input (stdin): JSON with {"tool_input": {"file_path": "..."}}
"""
import json
import subprocess
import sys
from pathlib import Path


def run_ruff(file_path: str) -> tuple[bool, str]:
    result = subprocess.run(
        ["ruff", "check", "--select=E,F,W,I", file_path],
        capture_output=True, text=True,
    )
    return result.returncode == 0, result.stdout + result.stderr


def run_mypy(file_path: str) -> tuple[bool, str]:
    result = subprocess.run(
        ["mypy", "--ignore-missing-imports", "--no-error-summary", file_path],
        capture_output=True, text=True,
    )
    return result.returncode == 0, result.stdout + result.stderr


def main():
    try:
        payload = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    file_path = payload.get("tool_input", {}).get("file_path", "")
    if not file_path or not file_path.endswith(".py"):
        sys.exit(0)  # Only lint Python files

    path = Path(file_path)
    if not path.exists():
        sys.exit(0)

    print(f"\n--- Linting {path.name} ---")

    ruff_ok, ruff_out = run_ruff(file_path)
    if not ruff_ok:
        print(f"ruff findings:\n{ruff_out}")
    else:
        print("ruff: no issues found")

    # mypy only on non-test files to avoid noise
    if "test_" not in path.name and "_test" not in path.name:
        mypy_ok, mypy_out = run_mypy(file_path)
        if not mypy_ok:
            print(f"mypy findings:\n{mypy_out}")
        else:
            print("mypy: no type errors found")

    print("--- End lint ---\n")
    sys.exit(0)  # Never block — lint is advisory only


if __name__ == "__main__":
    main()
