"""
Adaption Adaptive Data API Client

Programmatic integration with Adaption's platform (adaptionlabs.ai).
Uses the Python SDK patterns with httpx for async operations.

Demonstrates all required Adaption features:
- Forge: PDF → structured data
- Expand: 242-language expansion
- Blueprint: quality constraint specification
- Evaluate: automated quality scoring
- Export: HuggingFace-ready Parquet export
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from proxim.config.settings import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------


class IngestRequest:
    """Maps a batch of Proxim session records for Adaption ingest."""

    def __init__(
        self,
        records: list[dict[str, Any]],
        schema_id: str = "pharma_roleplay_v2",
        domain_tags: list[str] | None = None,
    ):
        self.records = records
        self.schema_id = schema_id
        self.domain_tags = domain_tags or ["healthcare", "pharma", "HCP_interaction", "India"]

    def to_payload(self) -> dict[str, Any]:
        return {
            "source_id": "proxim_session_export",
            "data": self.records,
            "schema": self.schema_id,
            "domain_tags": self.domain_tags,
            "language_hint": "auto",  # Adaption auto-detects per record
        }


class AdaptRequest:
    """Adaptation request covering multilingual expansion and quality rewriting."""

    def __init__(
        self,
        record_ids: list[str],
        target_languages: list[str],
        rewrite_guidance: str | None = None,
        anchor_fields: list[str] | None = None,
    ):
        self.record_ids = record_ids
        self.target_languages = target_languages
        self.rewrite_guidance = rewrite_guidance
        # Fields that must not be modified during adaptation
        self.anchor_fields = anchor_fields or [
            "compliance_flags",
            "medical_claims",
            "scenario_id",
            "doctor_persona_type",
        ]

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "record_ids": self.record_ids,
            "target_languages": self.target_languages,
            "domain": "pharmaceutical_sales",
            "glossary_id": settings.adaption_glossary_id,
            "preserve_fields": self.anchor_fields,
            "style_config": {
                "formality": "high",
                "regional_norms": True,
                "back_translation_qa": True,
                "honorific_conventions": True,
            },
        }
        if self.rewrite_guidance:
            payload["rewrite_guidance"] = self.rewrite_guidance
            # When rewriting, free up phrasing fields only
            payload["free_fields"] = [
                "phrasing",
                "discourse_markers",
                "register",
                "sentence_structure",
            ]
        return payload


class BlueprintSpec:
    """
    Adaption Blueprint: encodes dataset quality constraints.

    Constraints enforced:
    1. No off-label drug claims in rep turns
    2. Required regulatory disclosures must be present
    3. Proportional coverage of all 6 doctor persona types
    4. Minimum 4 turns per conversation
    5. All 10 Indian target languages represented
    """

    def to_payload(self) -> dict[str, Any]:
        return {
            "blueprint_id": f"proxim_pharma_blueprint_v1",
            "description": (
                "Quality constraints for ProximConv multilingual pharma HCP dataset"
            ),
            "constraints": [
                {
                    "name": "no_off_label_claims",
                    "type": "content_filter",
                    "field": "turns[speaker=rep].text",
                    "rule": "must_not_contain_pattern",
                    "pattern_group": "off_label_pharma_claims",
                    "severity": "blocking",
                },
                {
                    "name": "required_disclosures_present",
                    "type": "content_requirement",
                    "field": "turns",
                    "rule": "at_least_one_turn_matches",
                    "match_pattern_group": "regulatory_disclosure_phrases",
                    "severity": "blocking",
                },
                {
                    "name": "persona_balance",
                    "type": "distribution",
                    "field": "doctor_persona_type",
                    "rule": "proportional",
                    "target_distribution": {
                        "skeptical_cardiologist": 0.167,
                        "budget_conscious_gp": 0.167,
                        "research_oriented_oncologist": 0.167,
                        "compliance_focused_hospital_administrator": 0.167,
                        "rural_phc_doctor": 0.167,
                        "time_pressured_specialist": 0.167,
                    },
                    "tolerance": 0.05,
                    "severity": "warning",
                },
                {
                    "name": "minimum_turn_count",
                    "type": "structural",
                    "field": "turn_count",
                    "rule": "gte",
                    "value": 4,
                    "severity": "blocking",
                },
                {
                    "name": "language_coverage",
                    "type": "distribution",
                    "field": "language",
                    "rule": "all_present",
                    "required_values": [
                        "en", "hi-en", "hi", "ta", "te",
                        "bn", "mr", "kn", "gu", "ml",
                    ],
                    "severity": "warning",
                },
            ],
        }


class EvaluateRequest:
    """Evaluation rubric definition for Adaption Evaluate pipeline."""

    def to_payload(self, dataset_version_id: str, webhook_url: str) -> dict[str, Any]:
        return {
            "dataset_version_id": dataset_version_id,
            "rubric": {
                "dimensions": [
                    {
                        "name": "medical_accuracy",
                        "evaluator": "llm",
                        "model": "gpt-4o",
                        "prompt_template": "eval_medical_accuracy_pharma_v2",
                        "weight": 0.35,
                        "scale": "1-5",
                        "description": "Factual accuracy of medical claims vs. drug monograph",
                    },
                    {
                        "name": "compliance_correctness",
                        "evaluator": "classifier",
                        "model": "proxim_compliance_classifier_v1",
                        "weight": 0.30,
                        "scale": "1-5",
                        "description": "Adherence to CDSCO, FDA, DPDP Act compliance rules",
                    },
                    {
                        "name": "translation_quality",
                        "evaluator": "comet",
                        "model": "wmt22-comet-da",
                        "weight": 0.20,
                        "scale": "0-1",
                        "apply_to": "non_english_only",
                        "description": "COMET score for translated records vs. English source",
                    },
                    {
                        "name": "dialogue_naturalness",
                        "evaluator": "bertscore",
                        "model": "roberta-large",
                        "weight": 0.15,
                        "scale": "1-5",
                        "description": "Conversational naturalness and discourse coherence",
                    },
                ],
                "aggregate_fn": "weighted_mean",
                "publish_threshold": 4.0,
                "requeue_threshold": 3.0,
                "human_review_below": 2.5,
            },
            "webhook_url": webhook_url,
            "stratified_sample": {
                "min_per_language": 100,
                "min_per_scenario_tag": 50,
            },
        }


# ---------------------------------------------------------------------------
# API Client
# ---------------------------------------------------------------------------


class AdaptionClient:
    """
    Async client for the Adaption Adaptive Data API.

    Usage:
        async with AdaptionClient() as client:
            job_id = await client.ingest(records)
            adapt_id = await client.adapt(record_ids, target_languages)
            eval_id = await client.evaluate(dataset_version_id)
            parquet_path = await client.export(dataset_version_id)
    """

    BASE_URL = "https://api.adaptionlabs.ai/v1"

    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or settings.adaption_api_key
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "AdaptionClient":
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "X-Client-Name": "proxim-agents",
                "X-Client-Version": "1.0.0",
            },
            timeout=httpx.Timeout(60.0, connect=10.0),
        )
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._client:
            await self._client.aclose()

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(5),
    )
    async def _post(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        assert self._client is not None, "Client not initialized. Use async context manager."
        response = await self._client.post(endpoint, json=payload)
        response.raise_for_status()
        return response.json()

    @retry(
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(5),
    )
    async def _get(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert self._client is not None
        response = await self._client.get(endpoint, params=params)
        response.raise_for_status()
        return response.json()

    # ------------------------------------------------------------------
    # Core pipeline methods
    # ------------------------------------------------------------------

    async def ingest(self, records: list[dict[str, Any]]) -> str:
        """
        Ingest Proxim session records into Adaption.

        Returns: ingest_job_id
        """
        request = IngestRequest(records)
        logger.info("Ingesting %d records into Adaption", len(records))
        result = await self._post("/ingest", request.to_payload())
        job_id: str = result["ingest_job_id"]
        logger.info("Ingest job created: %s", job_id)
        return job_id

    async def upload_file(self, file_path: Path, schema_id: str = "pharma_roleplay_v2") -> str:
        """
        Upload a JSONL file directly to Adaption.

        Equivalent to: datasets.upload_file() in the Adaption Python SDK.
        Returns: ingest_job_id
        """
        assert self._client is not None
        logger.info("Uploading file: %s", file_path)
        with open(file_path, "rb") as f:
            response = await self._client.post(
                "/ingest/file",
                files={"file": (file_path.name, f, "application/x-ndjson")},
                data={"schema_id": schema_id, "source_id": "proxim_file_upload"},
            )
        response.raise_for_status()
        result = response.json()
        job_id: str = result["ingest_job_id"]
        logger.info("File upload ingest job: %s", job_id)
        return job_id

    async def forge_pdf(self, pdf_path: Path, document_type: str) -> str:
        """
        Use Adaption Forge to convert a regulatory PDF into structured Q&A pairs.

        Args:
            pdf_path: Path to PDF file (CDSCO guidelines, DPDP Act, etc.)
            document_type: 'compliance_guidelines' | 'drug_label' | 'regulatory_act'

        Returns: forge_job_id
        """
        assert self._client is not None
        logger.info("Submitting PDF to Forge: %s (type=%s)", pdf_path.name, document_type)
        with open(pdf_path, "rb") as f:
            response = await self._client.post(
                "/forge/ingest",
                files={"file": (pdf_path.name, f, "application/pdf")},
                data={
                    "document_type": document_type,
                    "output_format": "qa_pairs",
                    "domain": "pharmaceutical_compliance",
                    "target_languages": json.dumps(
                        ["hi", "ta", "te", "bn", "mr", "kn", "gu", "ml"]
                    ),
                    "source_label": pdf_path.stem,
                },
            )
        response.raise_for_status()
        forge_job_id: str = response.json()["forge_job_id"]
        logger.info("Forge job created: %s", forge_job_id)
        return forge_job_id

    async def apply_blueprint(self, dataset_id: str) -> str:
        """
        Apply the Proxim Blueprint to enforce quality constraints.

        Returns: blueprint_application_id
        """
        spec = BlueprintSpec()
        payload = spec.to_payload()
        payload["dataset_id"] = dataset_id
        logger.info("Applying Blueprint to dataset %s", dataset_id)
        result = await self._post("/blueprint/apply", payload)
        return result["blueprint_application_id"]

    async def adapt(
        self,
        record_ids: list[str],
        target_languages: list[str],
        rewrite_guidance: str | None = None,
    ) -> str:
        """
        Trigger multilingual adaptation using Adaption's 242-language capability.

        Returns: adaptation_job_id
        """
        request = AdaptRequest(record_ids, target_languages, rewrite_guidance)
        logger.info(
            "Adapting %d records to %d languages",
            len(record_ids),
            len(target_languages),
        )
        result = await self._post("/adapt", request.to_payload())
        job_id: str = result["adaptation_job_id"]
        logger.info("Adaptation job: %s", job_id)
        return job_id

    async def evaluate(
        self,
        dataset_version_id: str,
        webhook_url: str,
    ) -> str:
        """
        Run the Adaption Evaluate pipeline on a dataset version.

        Returns: evaluation_run_id
        """
        request = EvaluateRequest()
        payload = request.to_payload(dataset_version_id, webhook_url)
        logger.info("Starting evaluation for dataset version: %s", dataset_version_id)
        result = await self._post("/evaluate", payload)
        eval_id: str = result["evaluation_run_id"]
        logger.info("Evaluation run: %s", eval_id)
        return eval_id

    async def export(
        self,
        dataset_version_id: str,
        output_dir: Path,
        split: str = "train:0.8,val:0.1,test:0.1",
    ) -> Path:
        """
        Export adapted + evaluated dataset as HuggingFace-compatible Parquet files.

        Returns: Path to downloaded export directory
        """
        logger.info("Exporting dataset version %s", dataset_version_id)
        result = await self._get(
            "/export",
            params={
                "version": dataset_version_id,
                "format": "hf_datasets",
                "split": split,
            },
        )
        download_url: str = result["download_url"]

        # Download the export archive
        output_dir.mkdir(parents=True, exist_ok=True)
        archive_path = output_dir / f"{dataset_version_id}.tar.gz"

        async with httpx.AsyncClient() as dl_client:
            async with dl_client.stream("GET", download_url) as response:
                with open(archive_path, "wb") as f:
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        f.write(chunk)

        logger.info("Export downloaded: %s", archive_path)
        return archive_path

    async def get_job_status(self, job_id: str, job_type: str) -> dict[str, Any]:
        """Poll job status. job_type: 'ingest' | 'adapt' | 'evaluate' | 'forge'"""
        return await self._get(f"/status/{job_type}/{job_id}")

    async def wait_for_job(
        self, job_id: str, job_type: str, poll_interval: int = 15
    ) -> dict[str, Any]:
        """
        Poll until job reaches terminal state.
        Terminal states: 'completed', 'failed', 'cancelled'
        """
        while True:
            status = await self.get_job_status(job_id, job_type)
            state = status.get("state", "unknown")
            logger.info("Job %s (%s): %s", job_id, job_type, state)
            if state in ("completed", "failed", "cancelled"):
                if state == "failed":
                    raise RuntimeError(
                        f"Adaption job {job_id} failed: {status.get('error')}"
                    )
                return status
            await asyncio.sleep(poll_interval)

    # ------------------------------------------------------------------
    # Convenience: full pipeline in one call
    # ------------------------------------------------------------------

    async def run_full_pipeline(
        self,
        session_records: list[dict[str, Any]],
        target_languages: list[str],
        export_output_dir: Path,
        webhook_base_url: str,
    ) -> dict[str, Any]:
        """
        Execute the complete Ingest → Adapt → Evaluate → Export pipeline.

        This is the primary method called by the Dataset Adaptation Agent.

        Returns: pipeline_result with job IDs, quality metrics, and export path
        """
        logger.info(
            "Starting full Adaption pipeline: %d records, %d target languages",
            len(session_records),
            len(target_languages),
        )

        # 1. Ingest
        ingest_job_id = await self.ingest(session_records)
        ingest_result = await self.wait_for_job(ingest_job_id, "ingest")
        record_ids: list[str] = ingest_result["record_ids"]
        dataset_id: str = ingest_result["dataset_id"]
        logger.info("Ingested %d records, dataset_id=%s", len(record_ids), dataset_id)

        # 2. Apply Blueprint
        blueprint_id = await self.apply_blueprint(dataset_id)
        await self.wait_for_job(blueprint_id, "blueprint")
        logger.info("Blueprint applied: %s", blueprint_id)

        # 3. Adapt (language expansion)
        adapt_job_id = await self.adapt(record_ids, target_languages)
        adapt_result = await self.wait_for_job(adapt_job_id, "adapt")
        dataset_version_id: str = adapt_result["dataset_version_id"]
        logger.info("Adaptation complete, version=%s", dataset_version_id)

        # 4. Evaluate
        eval_webhook = f"{webhook_base_url}/adaption/webhook/eval_complete"
        eval_job_id = await self.evaluate(dataset_version_id, eval_webhook)
        eval_result = await self.wait_for_job(eval_job_id, "evaluate")
        logger.info(
            "Evaluation complete. Published=%d, Requeued=%d, Review=%d",
            eval_result.get("published", 0),
            eval_result.get("requeued", 0),
            eval_result.get("human_review", 0),
        )

        # 5. Export
        export_path = await self.export(dataset_version_id, export_output_dir)

        return {
            "ingest_job_id": ingest_job_id,
            "blueprint_id": blueprint_id,
            "adapt_job_id": adapt_job_id,
            "eval_job_id": eval_job_id,
            "dataset_version_id": dataset_version_id,
            "eval_summary": eval_result,
            "export_path": str(export_path),
        }
