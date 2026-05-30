#!/usr/bin/env python3
"""
PostToolUse hook — Write and Edit tools.

Validates JSONL data files against the pharma_roleplay_v2 Adaption schema.
Also validates Parquet export files for required columns.
Prints a concise validation report. Non-blocking.

Input (stdin): JSON with {"tool_input": {"file_path": "..."}}
"""
import json
import sys
from pathlib import Path

REQUIRED_FIELDS = {
    "session_id",
    "turn_id",
    "scenario_id",
    "language",
    "rep_utterance",
    "doctor_utterance",
    "doctor_persona_id",
}

VALID_COMPLIANCE_SEVERITIES = {"HIGH", "MEDIUM", "LOW", "INFO"}

VALID_BCP47_PREFIXES = {
    "en", "de", "fr", "es", "it", "pt", "ja", "ko", "zh",
    "hi", "ta", "te", "bn", "mr", "kn", "gu", "ml", "pa",
    "ar", "tr", "pl", "ru", "nl", "sv",
}


def validate_turn(record: dict, line_num: int) -> list[str]:
    errors = []

    # Check required fields
    for field in REQUIRED_FIELDS:
        if field not in record or not record[field]:
            errors.append(f"Line {line_num}: missing required field '{field}'")

    # Validate language tag
    lang = record.get("language", "")
    lang_prefix = lang.split("-")[0].lower() if lang else ""
    if lang_prefix and lang_prefix not in VALID_BCP47_PREFIXES:
        errors.append(
            f"Line {line_num}: unrecognised language prefix '{lang_prefix}' in '{lang}'"
        )

    # Validate compliance_flags structure
    flags = record.get("compliance_flags", [])
    if not isinstance(flags, list):
        errors.append(f"Line {line_num}: compliance_flags must be an array")
    else:
        for i, flag in enumerate(flags):
            if not isinstance(flag, dict):
                errors.append(f"Line {line_num}: compliance_flags[{i}] must be an object")
                continue
            if "severity" in flag and flag["severity"] not in VALID_COMPLIANCE_SEVERITIES:
                errors.append(
                    f"Line {line_num}: compliance_flags[{i}].severity "
                    f"'{flag['severity']}' not in {VALID_COMPLIANCE_SEVERITIES}"
                )
            if "confidence" in flag:
                conf = flag["confidence"]
                if not isinstance(conf, (int, float)) or not (0.0 <= conf <= 1.0):
                    errors.append(
                        f"Line {line_num}: compliance_flags[{i}].confidence "
                        f"must be float in [0, 1], got {conf!r}"
                    )

    # Validate overall_compliance_score
    score = record.get("overall_compliance_score")
    if score is not None:
        if not isinstance(score, (int, float)) or not (0.0 <= score <= 1.0):
            errors.append(
                f"Line {line_num}: overall_compliance_score must be float in [0, 1], got {score!r}"
            )

    # Warn if utterances are suspiciously short
    rep = record.get("rep_utterance", "")
    doc = record.get("doctor_utterance", "")
    if len(rep.split()) < 3:
        errors.append(f"Line {line_num}: rep_utterance is very short (< 3 words) — check quality")
    if len(doc.split()) < 3:
        errors.append(f"Line {line_num}: doctor_utterance is very short (< 3 words) — check quality")

    return errors


def validate_jsonl(file_path: Path) -> tuple[int, int, list[str]]:
    """Returns (total_records, valid_records, all_errors)."""
    total = 0
    valid = 0
    all_errors = []

    with open(file_path) as f:
        for line_num, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            total += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError as e:
                all_errors.append(f"Line {line_num}: invalid JSON — {e}")
                continue
            errors = validate_turn(record, line_num)
            if errors:
                all_errors.extend(errors)
            else:
                valid += 1

    return total, valid, all_errors


def validate_parquet(file_path: Path) -> tuple[int, int, list[str]]:
    """Validate a Parquet file for required columns."""
    try:
        import pyarrow.parquet as pq
    except ImportError:
        return 0, 0, ["pyarrow not installed — skipping Parquet validation"]

    errors = []
    table = pq.read_table(file_path)
    columns = set(table.schema.names)
    total = len(table)

    for field in REQUIRED_FIELDS:
        if field not in columns:
            errors.append(f"Missing required column: '{field}'")

    # Check for null values in required columns
    for field in REQUIRED_FIELDS:
        if field in columns:
            null_count = table.column(field).null_count
            if null_count > 0:
                errors.append(f"Column '{field}' has {null_count} null values")

    valid = total - (len(errors) > 0)  # crude: 0 or total
    return total, valid if not errors else 0, errors


def main():
    try:
        payload = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    file_path_str = payload.get("tool_input", {}).get("file_path", "")
    if not file_path_str:
        sys.exit(0)

    path = Path(file_path_str)
    if not path.exists():
        sys.exit(0)

    suffix = path.suffix.lower()

    if suffix == ".jsonl" and "session" in path.name.lower() or "conversation" in path.name.lower():
        total, valid, errors = validate_jsonl(path)
    elif suffix == ".parquet":
        total, valid, errors = validate_parquet(path)
    else:
        sys.exit(0)  # Not a dataset file we care about

    print(f"\n--- Dataset Schema Validation: {path.name} ---")
    print(f"Records checked: {total} | Valid: {valid} | Issues: {len(errors)}")

    if errors:
        # Show first 10 errors to avoid flooding output
        shown = errors[:10]
        for err in shown:
            print(f"  WARN: {err}")
        if len(errors) > 10:
            print(f"  ... and {len(errors) - 10} more issues (run full validation for details)")
        if len(errors) > total * 0.2:
            print(f"  ERROR: More than 20% of records have issues. Check schema mapping.")
    else:
        print("  All records passed schema validation.")

    print("--- End validation ---\n")
    sys.exit(0)  # Advisory only


if __name__ == "__main__":
    main()
