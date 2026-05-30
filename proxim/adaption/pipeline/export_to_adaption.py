"""
export_to_adaption.py

Converts Proxim session logs to Adaption-compatible JSONL format
and orchestrates the full ingest → adapt → evaluate → export pipeline.

This is the bridge between Proxim's internal data model and Adaption's API.
Called by the Dataset Adaptation Agent (Celery worker) after each session batch.

Usage:
    python -m proxim.adaption.pipeline.export_to_adaption \
        --session-ids "abc123,def456" \
        --target-languages "hi,ta,te,bn,mr,kn,gu,ml" \
        --output-dir ./exports
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import click

from proxim.adaption.client.adaption_client import AdaptionClient
from proxim.config.settings import settings

logger = logging.getLogger(__name__)

# Indian languages targeted for the HackIndia Adaption track
DEFAULT_TARGET_LANGUAGES = ["hi", "hi-en", "ta", "te", "bn", "mr", "kn", "gu", "ml"]


# ---------------------------------------------------------------------------
# Schema mapping: Proxim internal → Adaption format
# ---------------------------------------------------------------------------


def map_session_to_adaption_record(session: dict[str, Any]) -> dict[str, Any]:
    """
    Map a Proxim session record to the Adaption ingest schema.

    Input: raw session JSONL record from Proxim backend
    Output: Adaption-compatible conversation record

    This function is the critical bridge. Every field must map correctly
    for Adaption's downstream Forge/Blueprint/Evaluate to work.
    """
    turns = session.get("turns", [])

    return {
        # Identity
        "id": f"proxim_{session['session_id']}",
        "source": "proxim_v1",
        "domain": "pharmaceutical_sales_training",

        # Language metadata (Adaption uses this for Expand routing)
        "language": session.get("language", "en"),
        "language_confidence": session.get("language_confidence", 1.0),

        # Conversation content
        "conversation": [
            {
                "role": turn["speaker"],  # "rep" or "doctor"
                "content": turn["text"],
                "turn_id": turn.get("turn_id", f"t_{i}"),
                "timestamp_ms": turn.get("timestamp_ms", 0),
            }
            for i, turn in enumerate(turns)
        ],

        # Structured annotations (preserved through adaptation as anchor fields)
        "compliance_flags": session.get("compliance_flags", []),
        "is_clean_example": len([
            f for f in session.get("compliance_flags", [])
            if f.get("severity") == "HIGH"
        ]) == 0,

        # Scenario metadata (preserved as anchor fields)
        "scenario_id": session.get("scenario_id", ""),
        "scenario_tags": session.get("scenario_tags", []),
        "doctor_persona_type": session.get("doctor_persona", {}).get("persona_type", ""),
        "doctor_specialty": session.get("doctor_persona", {}).get("specialty", ""),

        # Quality signals from Proxim scoring
        "scorecard_overall": session.get("scorecard", {}).get("overall_score"),
        "certification_status": session.get("scorecard", {}).get("certification_status"),

        # Governance
        "pii_scrubbed": True,
        "proxim_session_id": session["session_id"],
    }


def sessions_to_jsonl(
    sessions: list[dict[str, Any]], output_path: Path
) -> tuple[Path, int]:
    """
    Convert a list of Proxim session records to JSONL for Adaption upload.

    Returns: (path to JSONL file, record count)
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with open(output_path, "w", encoding="utf-8") as f:
        for session in sessions:
            try:
                record = map_session_to_adaption_record(session)
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                count += 1
            except (KeyError, TypeError) as e:
                logger.warning(
                    "Skipping session %s due to mapping error: %s",
                    session.get("session_id", "unknown"),
                    e,
                )
    logger.info("Wrote %d records to %s", count, output_path)
    return output_path, count


# ---------------------------------------------------------------------------
# Main pipeline orchestrator
# ---------------------------------------------------------------------------


async def run_export_pipeline(
    session_ids: list[str],
    target_languages: list[str],
    output_dir: Path,
    fetch_from_db: bool = True,
) -> dict[str, Any]:
    """
    Full pipeline: fetch sessions → convert → ingest → adapt → evaluate → export.

    Args:
        session_ids: List of Proxim session IDs to process
        target_languages: BCP-47 language codes for Adaption Expand
        output_dir: Local directory for export artifacts
        fetch_from_db: If True, fetch sessions from PostgreSQL; if False, expects
                       pre-loaded test data in output_dir/raw_sessions.jsonl

    Returns:
        dict with pipeline job IDs, quality metrics, and export path
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: Fetch raw sessions
    if fetch_from_db:
        sessions = await _fetch_sessions_from_db(session_ids)
    else:
        # Load from pre-existing JSONL (useful for demo/testing)
        raw_path = output_dir / "raw_sessions.jsonl"
        sessions = []
        with open(raw_path, encoding="utf-8") as f:
            for line in f:
                sessions.append(json.loads(line))
        logger.info("Loaded %d sessions from %s", len(sessions), raw_path)

    if not sessions:
        raise ValueError(f"No sessions found for IDs: {session_ids}")

    # Step 2: Convert to JSONL for Adaption
    jsonl_path = output_dir / "adaption_ingest.jsonl"
    _, record_count = sessions_to_jsonl(sessions, jsonl_path)
    logger.info("Converted %d sessions to Adaption format", record_count)

    # Step 3: Run the Adaption pipeline
    async with AdaptionClient() as client:
        # Load JSONL records for batch ingest
        records = []
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                records.append(json.loads(line))

        pipeline_result = await client.run_full_pipeline(
            session_records=records,
            target_languages=target_languages,
            export_output_dir=output_dir / "adaption_export",
            webhook_base_url=settings.webhook_base_url,
        )

    # Step 4: Log quality delta
    eval_summary = pipeline_result.get("eval_summary", {})
    published = eval_summary.get("published", 0)
    total = eval_summary.get("total", record_count)
    publish_rate = published / total if total > 0 else 0

    logger.info(
        "Pipeline complete. Publish rate: %.1f%% (%d/%d). Export: %s",
        publish_rate * 100,
        published,
        total,
        pipeline_result["export_path"],
    )

    return {
        **pipeline_result,
        "record_count_ingested": record_count,
        "publish_rate": publish_rate,
        "target_languages": target_languages,
    }


async def _fetch_sessions_from_db(session_ids: list[str]) -> list[dict[str, Any]]:
    """
    Fetch session records from PostgreSQL + S3.
    Stub implementation — replace with actual DB query in production.
    """
    # Production implementation:
    # async with AsyncSession(engine) as db:
    #     sessions = await db.execute(
    #         select(Session).where(Session.session_id.in_(session_ids))
    #     )
    #     return [s.to_export_dict() for s in sessions.scalars()]
    raise NotImplementedError(
        "DB fetch not implemented in stub. "
        "Pass fetch_from_db=False with a raw_sessions.jsonl file for demo mode."
    )


# ---------------------------------------------------------------------------
# Forge pipeline: PDF → structured Q&A via Adaption Forge
# ---------------------------------------------------------------------------


async def run_forge_pipeline(
    pdf_paths: list[Path],
    document_type: str,
    output_dir: Path,
) -> dict[str, Any]:
    """
    Convert regulatory PDFs to structured Q&A pairs using Adaption Forge.

    Target PDFs:
    - CDSCO Drug Promotional Guidelines 2019
    - DPDP Act 2023
    - PhRMA Code 2022

    Returns: dict with forge_job_ids and output paths
    """
    results = []
    async with AdaptionClient() as client:
        for pdf_path in pdf_paths:
            logger.info("Processing PDF via Forge: %s", pdf_path.name)
            forge_job_id = await client.forge_pdf(pdf_path, document_type)
            forge_result = await client.wait_for_job(forge_job_id, "forge")

            results.append({
                "pdf": pdf_path.name,
                "forge_job_id": forge_job_id,
                "qa_pairs_generated": forge_result.get("record_count", 0),
                "dataset_id": forge_result.get("dataset_id"),
            })
            logger.info(
                "Forge complete for %s: %d Q&A pairs",
                pdf_path.name,
                forge_result.get("record_count", 0),
            )

    return {"forge_results": results}


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


@click.command()
@click.option("--session-ids", default="", help="Comma-separated session IDs")
@click.option(
    "--target-languages",
    default=",".join(DEFAULT_TARGET_LANGUAGES),
    help="Comma-separated BCP-47 language codes",
)
@click.option(
    "--output-dir",
    default="./exports",
    type=click.Path(),
    help="Output directory for export artifacts",
)
@click.option(
    "--demo-mode",
    is_flag=True,
    default=False,
    help="Use pre-existing raw_sessions.jsonl (no DB connection required)",
)
@click.option(
    "--forge-pdf",
    multiple=True,
    type=click.Path(exists=True),
    help="PDF file(s) to process through Adaption Forge",
)
def main(
    session_ids: str,
    target_languages: str,
    output_dir: str,
    demo_mode: bool,
    forge_pdf: tuple[str, ...],
) -> None:
    """
    Export Proxim sessions to Adaption and run the full dataset pipeline.

    Example:
        python -m proxim.adaption.pipeline.export_to_adaption \\
            --demo-mode \\
            --target-languages "hi,ta,te,bn" \\
            --output-dir ./exports/run_001 \\
            --forge-pdf ./docs/CDSCO_Guidelines.pdf
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    output = Path(output_dir)
    langs = [l.strip() for l in target_languages.split(",") if l.strip()]
    ids = [s.strip() for s in session_ids.split(",") if s.strip()]

    if forge_pdf:
        # Run Forge pipeline on PDFs
        forge_result = asyncio.run(
            run_forge_pipeline(
                pdf_paths=[Path(p) for p in forge_pdf],
                document_type="compliance_guidelines",
                output_dir=output,
            )
        )
        click.echo(json.dumps(forge_result, indent=2))

    if ids or demo_mode:
        result = asyncio.run(
            run_export_pipeline(
                session_ids=ids,
                target_languages=langs,
                output_dir=output,
                fetch_from_db=not demo_mode,
            )
        )
        click.echo(json.dumps(
            {k: v for k, v in result.items() if k != "export_path"},
            indent=2,
        ))
        click.echo(f"\nExport path: {result['export_path']}")


if __name__ == "__main__":
    main()
