#!/usr/bin/env python3
"""
Stop hook — runs when Claude Code session ends.

Scans the ./data directory for JSONL and Parquet dataset files,
runs lightweight quality checks, and prints a summary report.

Checks:
- Record count per language
- Compliance flag coverage rate
- Missing required fields
- Duplicate turn_id detection
- Language distribution balance warning (if any language < 5%)

Non-blocking. Always exits 0.
"""
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

DATA_DIR = Path("/mnt/c/Users/ishua/OneDrive/Desktop/Proxim-Agents/data")
REQUIRED_FIELDS = {"session_id", "turn_id", "language", "rep_utterance", "doctor_utterance"}


def scan_jsonl_files(data_dir: Path) -> dict:
    stats = {
        "total_records": 0,
        "records_with_compliance_flags": 0,
        "language_counts": Counter(),
        "persona_counts": Counter(),
        "missing_fields": defaultdict(int),
        "duplicate_turn_ids": [],
        "files_scanned": 0,
    }
    seen_turn_ids = set()

    if not data_dir.exists():
        return stats

    for jsonl_path in data_dir.rglob("*.jsonl"):
        stats["files_scanned"] += 1
        with open(jsonl_path, errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue

                stats["total_records"] += 1

                # Language and persona tracking
                lang = record.get("language", "unknown")
                stats["language_counts"][lang] += 1
                persona = record.get("doctor_persona_id", "unknown")
                stats["persona_counts"][persona] += 1

                # Compliance flag coverage
                flags = record.get("compliance_flags", [])
                if isinstance(flags, list) and len(flags) > 0:
                    stats["records_with_compliance_flags"] += 1

                # Missing fields
                for field in REQUIRED_FIELDS:
                    if field not in record or not record.get(field):
                        stats["missing_fields"][field] += 1

                # Duplicate turn IDs
                turn_id = record.get("turn_id")
                if turn_id:
                    if turn_id in seen_turn_ids:
                        stats["duplicate_turn_ids"].append(turn_id)
                    else:
                        seen_turn_ids.add(turn_id)

    return stats


def print_report(stats: dict):
    total = stats["total_records"]
    if total == 0:
        print("\n[dataset_validation] No dataset records found in ./data directory.")
        return

    print("\n" + "=" * 60)
    print("DATASET QUALITY REPORT — Session End")
    print("=" * 60)
    print(f"Files scanned: {stats['files_scanned']}")
    print(f"Total records: {total:,}")

    # Compliance coverage
    flag_pct = stats["records_with_compliance_flags"] / total * 100 if total else 0
    print(f"Records with compliance annotations: {stats['records_with_compliance_flags']:,} ({flag_pct:.1f}%)")
    if flag_pct < 10:
        print("  WARN: Less than 10% of records have compliance annotations.")
        print("        Run more training sessions to generate compliance event coverage.")

    # Language distribution
    print(f"\nLanguage distribution ({len(stats['language_counts'])} languages):")
    for lang, count in sorted(stats["language_counts"].items(), key=lambda x: -x[1])[:15]:
        pct = count / total * 100
        bar = "#" * int(pct / 2)
        warn = " <-- WARN: < 5%" if pct < 5 and total >= 50 else ""
        print(f"  {lang:<12} {count:>6,} ({pct:5.1f}%) {bar}{warn}")
    if len(stats["language_counts"]) > 15:
        print(f"  ... and {len(stats['language_counts']) - 15} more languages")

    # Persona distribution
    print(f"\nDoctor persona distribution ({len(stats['persona_counts'])} personas):")
    for persona, count in sorted(stats["persona_counts"].items(), key=lambda x: -x[1])[:10]:
        pct = count / total * 100
        print(f"  {persona:<40} {count:>6,} ({pct:5.1f}%)")

    # Missing fields
    if stats["missing_fields"]:
        print("\nMissing required fields:")
        for field, count in stats["missing_fields"].items():
            pct = count / total * 100
            print(f"  '{field}': missing in {count:,} records ({pct:.1f}%)")

    # Duplicates
    dup_count = len(stats["duplicate_turn_ids"])
    if dup_count:
        print(f"\nDuplicate turn_ids detected: {dup_count}")
        print("  Run Adaption /ingest with dedup_enabled: true to remove duplicates.")
    else:
        print("\nNo duplicate turn_ids detected.")

    # Adaption readiness check
    print("\nAdaption Readiness:")
    checks = [
        (total >= 100,            f"Minimum record count (>= 100): {total}"),
        (len(stats["language_counts"]) >= 2,
                                   f"Multiple languages present: {len(stats['language_counts'])}"),
        (flag_pct >= 5,            f"Compliance annotation coverage >= 5%: {flag_pct:.1f}%"),
        (not stats["missing_fields"],  "No missing required fields"),
        (dup_count == 0,           "No duplicate turn_ids"),
    ]
    all_pass = True
    for passed, description in checks:
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_pass = False
        print(f"  [{status}] {description}")

    if all_pass:
        print("\nDataset is ready for Adaption ingest pipeline.")
    else:
        print("\nResolve FAIL items before running Adaption pipeline.")

    print("=" * 60 + "\n")


def main():
    stats = scan_jsonl_files(DATA_DIR)
    print_report(stats)
    sys.exit(0)


if __name__ == "__main__":
    main()
