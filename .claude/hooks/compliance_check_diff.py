#!/usr/bin/env python3
"""
Stop hook — runs when Claude Code session ends.

Scans the current git diff (staged + unstaged) for:
1. Hardcoded API keys or credentials that should not be committed
2. PII patterns (phone numbers, Aadhaar-like patterns)
3. Off-label claim phrases that should never appear in code comments
   or template strings going into the training pipeline

Prints a formatted security report to stdout.
Exit 0 always — this is a report, not a blocker.
"""
import re
import subprocess
import sys

SECRET_PATTERNS = [
    (r"adpt_live_[a-zA-Z0-9]{20,}",         "Adaption live API key"),
    (r"sk-[a-zA-Z0-9]{40,}",                "OpenAI API key"),
    (r"sk-ant-[a-zA-Z0-9\-]{30,}",          "Anthropic API key"),
    (r"hf_[a-zA-Z0-9]{30,}",               "HuggingFace token"),
    (r"ghp_[a-zA-Z0-9]{36,}",              "GitHub PAT"),
    (r"(?i)password\s*[:=]\s*['\"][^'\"]{8,}['\"]", "hardcoded password"),
    (r"(?i)api_key\s*[:=]\s*['\"][^'\"]{8,}['\"]",  "hardcoded API key"),
]

PII_PATTERNS = [
    (r"\b[0-9]{12}\b",                      "possible Aadhaar number (12 digits)"),
    (r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",         "possible PAN card pattern"),
    (r"\b[6-9][0-9]{9}\b",                  "possible Indian mobile number"),
    (r"\b[0-9]{3}-[0-9]{2}-[0-9]{4}\b",    "possible US SSN"),
]

OFF_LABEL_PHRASES = [
    (r"(?i)pediatric\s+use\s+is\s+safe",    "off-label pediatric safety claim"),
    (r"(?i)cures?\s+(cancer|diabetes|hiv)", "unsubstantiated cure claim"),
    (r"(?i)no\s+side\s+effects",            "misleading safety claim"),
    (r"(?i)100%\s+effective",               "unsubstantiated efficacy claim"),
    (r"(?i)guarantee[sd]?\s+to\s+work",     "prohibited efficacy guarantee"),
]


def get_diff() -> str:
    """Get the full current diff (staged + unstaged)."""
    result = subprocess.run(
        ["git", "diff", "HEAD"],
        capture_output=True, text=True,
        cwd="/mnt/c/Users/ishua/OneDrive/Desktop/Proxim-Agents",
    )
    staged = subprocess.run(
        ["git", "diff", "--cached"],
        capture_output=True, text=True,
        cwd="/mnt/c/Users/ishua/OneDrive/Desktop/Proxim-Agents",
    )
    return result.stdout + staged.stdout


def scan_patterns(diff_text: str, patterns: list[tuple[str, str]]) -> list[tuple[str, str, str]]:
    """
    Returns list of (line, matched_text, label) for each finding.
    Only scans added lines (lines starting with +).
    """
    findings = []
    for line in diff_text.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for pattern, label in patterns:
            match = re.search(pattern, line)
            if match:
                findings.append((line[1:].strip(), match.group(), label))
    return findings


def main():
    diff = get_diff()
    if not diff:
        print("\n[compliance_check_diff] No git diff found — nothing to scan.")
        sys.exit(0)

    secret_findings = scan_patterns(diff, SECRET_PATTERNS)
    pii_findings = scan_patterns(diff, PII_PATTERNS)
    off_label_findings = scan_patterns(diff, OFF_LABEL_PHRASES)

    total = len(secret_findings) + len(pii_findings) + len(off_label_findings)

    print("\n" + "=" * 60)
    print("COMPLIANCE + SECURITY DIFF SCAN")
    print("=" * 60)

    if not total:
        print("PASS: No secrets, PII, or off-label claim patterns detected in diff.")
    else:
        if secret_findings:
            print(f"\nSECRETS DETECTED ({len(secret_findings)} finding(s)):")
            for line, match, label in secret_findings[:5]:
                redacted = match[:6] + "***" if len(match) > 6 else "***"
                print(f"  [{label}] matched: {redacted}")
                print(f"    in line: {line[:80]}{'...' if len(line) > 80 else ''}")

        if pii_findings:
            print(f"\nPII PATTERNS DETECTED ({len(pii_findings)} finding(s)):")
            for line, match, label in pii_findings[:5]:
                print(f"  [{label}]")
                print(f"    in line: {line[:80]}{'...' if len(line) > 80 else ''}")

        if off_label_findings:
            print(f"\nOFF-LABEL CLAIM PHRASES ({len(off_label_findings)} finding(s)):")
            for line, match, label in off_label_findings[:5]:
                print(f"  [{label}] phrase: '{match}'")
                print(f"    in line: {line[:80]}{'...' if len(line) > 80 else ''}")

        print(f"\nTotal findings: {total}")
        print("Review the above before committing. Secrets and PII must NOT be committed.")

    print("=" * 60 + "\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
