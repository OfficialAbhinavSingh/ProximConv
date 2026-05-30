#!/usr/bin/env python3
"""
PreToolUse hook — Bash commands.

Scans the incoming bash command string for patterns that indicate a secret
is about to be exposed in a command (e.g., echoed into a file, printed to
stdout, or passed as a CLI argument).

Input (stdin): JSON with {"tool_input": {"command": "..."}}
Output: exit 0 to allow, exit 2 to block with message.
"""
import json
import re
import sys

SECRET_PATTERNS = [
    (r"adpt_live_[a-zA-Z0-9]{20,}", "Adaption API key"),
    (r"sk-[a-zA-Z0-9]{40,}", "OpenAI API key"),
    (r"ANTHROPIC_API_KEY\s*=\s*sk-ant-", "Anthropic API key"),
    (r"hf_[a-zA-Z0-9]{30,}", "HuggingFace token"),
    (r"ghp_[a-zA-Z0-9]{36,}", "GitHub personal access token"),
    (r"xoxb-[0-9]+-[0-9]+-[a-zA-Z0-9]+", "Slack bot token"),
    (r"(?i)password\s*=\s*['\"][^'\"]{8,}['\"]", "hardcoded password"),
    (r"(?i)secret\s*=\s*['\"][^'\"]{8,}['\"]", "hardcoded secret"),
    (r"(?i)api_key\s*=\s*['\"][^'\"]{8,}['\"]", "hardcoded API key"),
    # PII patterns — prevent accidentally printing PII data to terminal
    (r"\b[0-9]{10}\b", "possible Indian mobile number (10 digits)"),
    (r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", "possible Aadhaar-like / PAN pattern"),
]

# Commands that are allowed to reference env vars by name (not value)
SAFE_COMMAND_PREFIXES = [
    "echo $",
    "export ",
    "printenv",
    "env | grep",
]


def main():
    try:
        payload = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)  # Cannot parse — allow and move on

    command = payload.get("tool_input", {}).get("command", "")
    if not command:
        sys.exit(0)

    # Allow safe inspection commands
    for prefix in SAFE_COMMAND_PREFIXES:
        if command.strip().startswith(prefix):
            sys.exit(0)

    findings = []
    for pattern, label in SECRET_PATTERNS:
        if re.search(pattern, command):
            findings.append(label)

    if findings:
        print(
            f"BLOCKED: Command appears to contain sensitive data: {', '.join(findings)}.\n"
            "Use environment variables instead of hardcoding secrets in commands.\n"
            "If this is a false positive, prefix the command with '# allow-secret' on the same line.",
            file=sys.stderr,
        )
        sys.exit(2)

    sys.exit(0)


if __name__ == "__main__":
    main()
