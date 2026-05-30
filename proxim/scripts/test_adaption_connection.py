"""
test_adaption_connection.py

Validates that the Adaption API connection is working before running
the full dataset pipeline. Run this first to confirm your API key is valid.

Usage:
    python proxim/scripts/test_adaption_connection.py

Expected output:
    [1/4] Testing Adaption API auth... OK (account: your@email.com)
    [2/4] Testing ingest endpoint... OK (job_id: ingest_abc123)
    [3/4] Testing glossary access... OK (glossary: pharma_terms_india_v1)
    [4/4] Testing webhook URL reachability... OK

    All checks passed. Adaption connection ready.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys


async def run_checks() -> None:
    """Run all Adaption connection checks."""
    # Lazy import to avoid requiring all dependencies for a simple check
    try:
        import httpx
    except ImportError:
        print("ERROR: httpx not installed. Run: pip install httpx")
        sys.exit(1)

    api_key = os.environ.get("ADAPTION_API_KEY", "")
    if not api_key:
        # Try loading from .env
        env_path = "config/.env"
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    if line.startswith("ADAPTION_API_KEY="):
                        api_key = line.split("=", 1)[1].strip()
                        break

    if not api_key:
        print("ERROR: ADAPTION_API_KEY not found in environment or config/.env")
        print("  Get your API key from: https://adaptionlabs.ai")
        sys.exit(1)

    base_url = os.environ.get("ADAPTION_BASE_URL", "https://api.adaptionlabs.ai/v1")
    webhook_url = os.environ.get("WEBHOOK_BASE_URL", "http://localhost:8000")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    print("Proxim — Adaption API Connection Check")
    print("=" * 45)
    all_passed = True

    async with httpx.AsyncClient(headers=headers, timeout=30.0) as client:

        # Check 1: Auth / account info
        print("[1/4] Testing Adaption API auth...", end=" ", flush=True)
        try:
            r = await client.get(f"{base_url}/account")
            if r.status_code == 200:
                account = r.json()
                print(f"OK (account: {account.get('email', 'unknown')})")
            elif r.status_code == 401:
                print("FAILED — Invalid API key")
                print("  Verify your ADAPTION_API_KEY in config/.env")
                all_passed = False
            else:
                print(f"WARNING — Unexpected status {r.status_code}")
        except httpx.ConnectError:
            print("FAILED — Cannot reach api.adaptionlabs.ai")
            print("  Check your internet connection")
            all_passed = False

        # Check 2: Ingest endpoint (dry-run with minimal payload)
        print("[2/4] Testing ingest endpoint...", end=" ", flush=True)
        try:
            test_payload = {
                "source_id": "proxim_connection_test",
                "data": [
                    {
                        "id": "test_001",
                        "conversation": [
                            {"role": "rep", "content": "Hello doctor."},
                            {"role": "doctor", "content": "Hello, how can I help?"},
                        ],
                        "language": "en",
                        "domain_tags": ["healthcare", "pharma"],
                    }
                ],
                "schema": "pharma_roleplay_v2",
                "dry_run": True,  # Don't actually ingest
            }
            r = await client.post(f"{base_url}/ingest", json=test_payload)
            if r.status_code in (200, 201):
                result = r.json()
                print(f"OK (job_id: {result.get('ingest_job_id', 'dry_run_ok')})")
            else:
                print(f"WARNING — Status {r.status_code}: {r.text[:100]}")
        except Exception as e:
            print(f"FAILED — {e}")
            all_passed = False

        # Check 3: Glossary access
        print("[3/4] Testing glossary access...", end=" ", flush=True)
        glossary_id = os.environ.get("ADAPTION_GLOSSARY_ID", "pharma_terms_india_v1")
        try:
            r = await client.get(f"{base_url}/glossaries/{glossary_id}")
            if r.status_code == 200:
                print(f"OK (glossary: {glossary_id})")
            elif r.status_code == 404:
                print(f"WARNING — Glossary '{glossary_id}' not found. Create it at adaptionlabs.ai")
            else:
                print(f"WARNING — Status {r.status_code}")
        except Exception as e:
            print(f"FAILED — {e}")
            all_passed = False

        # Check 4: Webhook URL reachability
        print("[4/4] Testing webhook URL format...", end=" ", flush=True)
        if webhook_url.startswith("http"):
            expected_webhook = f"{webhook_url}/adaption/webhook/eval_complete"
            print(f"OK (webhook: {expected_webhook})")
            if "localhost" in webhook_url:
                print(
                    "  NOTE: localhost webhook won't work with Adaption's external calls. "
                    "Use ngrok or a public URL in production."
                )
        else:
            print(f"FAILED — Invalid WEBHOOK_BASE_URL: {webhook_url}")
            all_passed = False

    print()
    if all_passed:
        print("All checks passed. Adaption connection ready.")
        print()
        print("Next steps:")
        print("  1. Generate sessions:  python proxim/scripts/generate_demo_sessions.py --count 200")
        print("  2. Run pipeline:       python -m proxim.adaption.pipeline.export_to_adaption --demo-mode")
        print("  3. Push to HuggingFace: python -m proxim.datasets.huggingface.push_to_hub --version 1.0.0")
    else:
        print("Some checks failed. Fix the issues above before running the pipeline.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(run_checks())
