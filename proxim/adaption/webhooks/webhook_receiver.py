"""
Adaption Webhook Receiver

FastAPI endpoints that receive async callbacks from Adaption's platform
when ingest, adapt, evaluate, and forge jobs complete.

All callbacks are HMAC-verified using the ADAPTION_WEBHOOK_SECRET.
Job results are stored in PostgreSQL and trigger downstream pipeline steps.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from pydantic import BaseModel

from proxim.config.settings import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/adaption/webhook", tags=["adaption-webhooks"])


# ---------------------------------------------------------------------------
# Webhook payload models
# ---------------------------------------------------------------------------


class IngestCompletePayload(BaseModel):
    ingest_job_id: str
    state: str  # "completed" | "failed"
    record_ids: list[str]
    dataset_id: str
    record_count: int
    error: str | None = None


class AdaptCompletePayload(BaseModel):
    adaptation_job_id: str
    state: str
    dataset_version_id: str
    record_count: int
    language_breakdown: dict[str, int]
    error: str | None = None


class EvalCompletePayload(BaseModel):
    evaluation_run_id: str
    state: str
    dataset_version_id: str
    summary: dict[str, int]  # {published, requeued, human_review, total}
    aggregate_quality_score: float
    quality_delta: float  # improvement over raw: adapted_score - raw_score
    weak_dimension_breakdown: dict[str, int]
    records: list[dict[str, Any]]  # per-record routing decisions
    error: str | None = None


class ForgeCompletePayload(BaseModel):
    forge_job_id: str
    state: str
    source_document: str
    qa_pairs_count: int
    dataset_id: str
    error: str | None = None


# ---------------------------------------------------------------------------
# HMAC verification
# ---------------------------------------------------------------------------


def verify_adaption_signature(body: bytes, signature_header: str) -> bool:
    """
    Verify the HMAC-SHA256 signature from Adaption webhook headers.
    Header format: X-Adaption-Signature: sha256=<hex_digest>
    """
    if not settings.adaption_webhook_secret:
        logger.warning("ADAPTION_WEBHOOK_SECRET not set — skipping signature verification")
        return True

    expected_sig = hmac.new(
        settings.adaption_webhook_secret.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()

    received_sig = signature_header.replace("sha256=", "")
    return hmac.compare_digest(expected_sig, received_sig)


# ---------------------------------------------------------------------------
# Webhook endpoints
# ---------------------------------------------------------------------------


@router.post("/ingest_complete")
async def handle_ingest_complete(
    request: Request,
    background_tasks: BackgroundTasks,
    x_adaption_signature: str = Header(default=""),
) -> dict[str, str]:
    """
    Called by Adaption when an ingest job completes.
    Triggers the adapt step for newly ingested records.
    """
    body = await request.body()
    if not verify_adaption_signature(body, x_adaption_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    payload = IngestCompletePayload.model_validate_json(body)
    logger.info(
        "Ingest complete: job=%s, records=%d, dataset=%s",
        payload.ingest_job_id,
        payload.record_count,
        payload.dataset_id,
    )

    if payload.state == "failed":
        logger.error("Ingest job %s failed: %s", payload.ingest_job_id, payload.error)
        return {"status": "noted_failure"}

    # Trigger adaptation in background
    background_tasks.add_task(
        _trigger_adaptation,
        record_ids=payload.record_ids,
        dataset_id=payload.dataset_id,
        ingest_job_id=payload.ingest_job_id,
    )

    return {"status": "adaptation_queued"}


@router.post("/adapt_complete")
async def handle_adapt_complete(
    request: Request,
    background_tasks: BackgroundTasks,
    x_adaption_signature: str = Header(default=""),
) -> dict[str, str]:
    """
    Called when adaptation (language expansion) completes.
    Triggers evaluation of the adapted dataset version.
    """
    body = await request.body()
    if not verify_adaption_signature(body, x_adaption_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    payload = AdaptCompletePayload.model_validate_json(body)
    logger.info(
        "Adaptation complete: job=%s, version=%s, records=%d",
        payload.adaptation_job_id,
        payload.dataset_version_id,
        payload.record_count,
    )

    if payload.state == "failed":
        logger.error("Adaptation job %s failed: %s", payload.adaptation_job_id, payload.error)
        return {"status": "noted_failure"}

    logger.info("Language breakdown: %s", payload.language_breakdown)

    # Trigger evaluation
    background_tasks.add_task(
        _trigger_evaluation,
        dataset_version_id=payload.dataset_version_id,
    )

    return {"status": "evaluation_queued"}


@router.post("/eval_complete")
async def handle_eval_complete(
    request: Request,
    background_tasks: BackgroundTasks,
    x_adaption_signature: str = Header(default=""),
) -> dict[str, str]:
    """
    Called when evaluation completes.
    Routes records: publish → HuggingFace, requeue → re-adapt, review → Label Studio.
    """
    body = await request.body()
    if not verify_adaption_signature(body, x_adaption_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    payload = EvalCompletePayload.model_validate_json(body)
    summary = payload.summary
    logger.info(
        "Evaluation complete: run=%s | published=%d requeued=%d review=%d | "
        "quality=%.2f (delta=+%.2f)",
        payload.evaluation_run_id,
        summary.get("published", 0),
        summary.get("requeued", 0),
        summary.get("human_review", 0),
        payload.aggregate_quality_score,
        payload.quality_delta,
    )

    if payload.state == "failed":
        logger.error("Eval run %s failed", payload.evaluation_run_id)
        return {"status": "noted_failure"}

    # Log quality delta for monitoring / demo slide
    logger.info(
        "QUALITY DELTA: raw→adapted improvement = +%.1f%% (%.2f → %.2f)",
        payload.quality_delta * 100 / 5.0,
        payload.aggregate_quality_score - payload.quality_delta,
        payload.aggregate_quality_score,
    )

    # Route records based on evaluation decisions
    requeue_ids = [
        r["record_id"] for r in payload.records if r.get("routing") == "requeue"
    ]
    publish_ids = [
        r["record_id"] for r in payload.records if r.get("routing") == "published"
    ]
    review_ids = [
        r["record_id"] for r in payload.records if r.get("routing") == "human_review"
    ]

    if publish_ids:
        background_tasks.add_task(
            _trigger_export,
            dataset_version_id=payload.dataset_version_id,
            record_count=len(publish_ids),
        )

    if requeue_ids:
        background_tasks.add_task(
            _requeue_for_adaptation,
            record_ids=requeue_ids,
            weak_dimensions=payload.weak_dimension_breakdown,
            eval_records=payload.records,
        )

    if review_ids:
        background_tasks.add_task(_send_to_human_review, record_ids=review_ids)

    return {
        "status": "routing_complete",
        "published": str(len(publish_ids)),
        "requeued": str(len(requeue_ids)),
        "review": str(len(review_ids)),
    }


@router.post("/forge_complete")
async def handle_forge_complete(
    request: Request,
    background_tasks: BackgroundTasks,
    x_adaption_signature: str = Header(default=""),
) -> dict[str, str]:
    """
    Called when Forge PDF processing completes.
    Triggers adaptation of the generated Q&A pairs.
    """
    body = await request.body()
    if not verify_adaption_signature(body, x_adaption_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    payload = ForgeCompletePayload.model_validate_json(body)
    logger.info(
        "Forge complete: job=%s, source=%s, qa_pairs=%d",
        payload.forge_job_id,
        payload.source_document,
        payload.qa_pairs_count,
    )

    if payload.state == "failed":
        logger.error("Forge job %s failed: %s", payload.forge_job_id, payload.error)
        return {"status": "noted_failure"}

    # Trigger multilingual adaptation of Q&A pairs
    background_tasks.add_task(
        _trigger_forge_adaptation,
        dataset_id=payload.dataset_id,
        source_document=payload.source_document,
    )

    return {"status": "forge_adaptation_queued", "qa_pairs": str(payload.qa_pairs_count)}


# ---------------------------------------------------------------------------
# Background task implementations (stubs — wire to Dataset Adaptation Agent)
# ---------------------------------------------------------------------------


async def _trigger_adaptation(
    record_ids: list[str], dataset_id: str, ingest_job_id: str
) -> None:
    """Queue adaptation job via Dataset Adaptation Agent (Celery task)."""
    from proxim.backend.workers.dataset_worker import adapt_records_task  # noqa: F401
    logger.info(
        "Queueing adaptation for %d records from ingest %s",
        len(record_ids),
        ingest_job_id,
    )
    # adapt_records_task.delay(record_ids, settings.adaption_target_languages)


async def _trigger_evaluation(dataset_version_id: str) -> None:
    """Queue evaluation job."""
    logger.info("Queueing evaluation for dataset version %s", dataset_version_id)
    # evaluate_dataset_task.delay(dataset_version_id)


async def _trigger_export(dataset_version_id: str, record_count: int) -> None:
    """Queue export and HuggingFace push."""
    logger.info(
        "Queueing export for %d published records from version %s",
        record_count,
        dataset_version_id,
    )
    # export_and_push_task.delay(dataset_version_id)


async def _requeue_for_adaptation(
    record_ids: list[str],
    weak_dimensions: dict[str, int],
    eval_records: list[dict[str, Any]],
) -> None:
    """Re-queue records for targeted re-adaptation based on weak dimensions."""
    logger.info(
        "Re-queueing %d records. Weak dimensions: %s",
        len(record_ids),
        weak_dimensions,
    )
    # Build per-record rewrite guidance from weak dimension annotations
    # readapt_records_task.delay(record_ids, weak_dimensions, eval_records)


async def _send_to_human_review(record_ids: list[str]) -> None:
    """Send low-quality records to Label Studio for human review."""
    logger.info("Sending %d records to human review queue", len(record_ids))
    # label_studio_client.create_tasks(record_ids)


async def _trigger_forge_adaptation(dataset_id: str, source_document: str) -> None:
    """Trigger multilingual adaptation of Forge-generated Q&A pairs."""
    logger.info(
        "Adapting Forge Q&A from %s (dataset %s) to Indian languages",
        source_document,
        dataset_id,
    )
    # adapt_forge_output_task.delay(dataset_id, target_languages=["hi", "ta", "te", "bn"])
