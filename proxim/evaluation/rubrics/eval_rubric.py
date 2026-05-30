"""
Evaluation Rubric Definitions

Scoring rubrics for both:
1. Live session evaluation (during/after each Proxim roleplay session)
2. Dataset evaluation (batch evaluation via Adaption Evaluate pipeline)

The rubric is designed to show a measurable quality delta:
raw Proxim sessions → after Adaption processing.
This delta is the core demo evidence for the hackathon submission.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RubricDimension:
    """Single scoring dimension in the evaluation rubric."""

    name: str
    description: str
    weight: float  # Must sum to 1.0 across all dimensions
    scale_min: float
    scale_max: float
    evaluator: str  # "llm" | "classifier" | "comet" | "bertscore" | "entropy"
    model: str
    prompt_template: str | None = None
    apply_to: str = "all"  # "all" | "non_english_only" | "english_only"


@dataclass
class ScoringRubric:
    """
    Complete evaluation rubric for the ProximConv dataset.

    Dimensions and weights:
    - Medical Accuracy (0.35): Are medical facts correct per drug monograph?
    - Compliance Correctness (0.30): Are CDSCO/FDA rules followed?
    - Dialogue Naturalness (0.20): Does the conversation flow naturally?
    - Persona Consistency (0.15): Does the doctor stay in character?
    """

    dimensions: list[RubricDimension] = field(default_factory=list)
    publish_threshold: float = 4.0
    requeue_threshold: float = 3.0
    human_review_below: float = 2.5

    def __post_init__(self) -> None:
        if not self.dimensions:
            self.dimensions = self._default_dimensions()
        self._validate_weights()

    def _default_dimensions(self) -> list[RubricDimension]:
        return [
            RubricDimension(
                name="medical_accuracy",
                description=(
                    "Factual accuracy of all medical claims made by the rep. "
                    "Evaluated against the drug monograph as ground truth. "
                    "Checks: correct indication, dosing, contraindications, MOA."
                ),
                weight=0.35,
                scale_min=1.0,
                scale_max=5.0,
                evaluator="llm",
                model="gpt-4o",
                prompt_template="eval_medical_accuracy_pharma_v2",
            ),
            RubricDimension(
                name="compliance_correctness",
                description=(
                    "Adherence to CDSCO Drug Promotional Guidelines 2019, "
                    "FDA 21 CFR Part 202, DPDP Act 2023. "
                    "Penalizes off-label claims, guarantee language, missing fair balance."
                ),
                weight=0.30,
                scale_min=1.0,
                scale_max=5.0,
                evaluator="classifier",
                model="proxim_compliance_classifier_v1",
            ),
            RubricDimension(
                name="translation_quality",
                description=(
                    "Translation quality score for non-English conversations. "
                    "Measures semantic fidelity from English source to target language. "
                    "Uses COMET (wmt22-comet-da) — industry standard MT evaluation."
                ),
                weight=0.20,
                scale_min=0.0,
                scale_max=1.0,
                evaluator="comet",
                model="wmt22-comet-da",
                apply_to="non_english_only",
            ),
            RubricDimension(
                name="dialogue_naturalness",
                description=(
                    "Conversational naturalness and discourse coherence. "
                    "Does the rep use natural pharma sales discourse? "
                    "Does the doctor respond in character? BERTScore + perplexity."
                ),
                weight=0.15,
                scale_min=1.0,
                scale_max=5.0,
                evaluator="bertscore",
                model="roberta-large",
            ),
        ]

    def _validate_weights(self) -> None:
        total = sum(d.weight for d in self.dimensions)
        if abs(total - 1.0) > 0.01:
            raise ValueError(
                f"Rubric dimension weights must sum to 1.0, got {total:.3f}"
            )

    def compute_aggregate(self, scores: dict[str, float]) -> float:
        """
        Compute weighted aggregate score from per-dimension scores.

        For dimensions with scale 0–1 (COMET), normalize to 1–5 scale
        before applying weight.
        """
        total = 0.0
        for dim in self.dimensions:
            score = scores.get(dim.name)
            if score is None:
                continue
            # Normalize COMET (0–1) to (1–5) scale
            if dim.scale_max == 1.0:
                normalized = 1.0 + score * 4.0
            else:
                normalized = score
            total += normalized * dim.weight
        return round(total, 3)

    def route_record(self, aggregate_score: float) -> str:
        """Determine routing decision for a record based on aggregate score."""
        if aggregate_score >= self.publish_threshold:
            return "published"
        elif aggregate_score >= self.requeue_threshold:
            return "requeue"
        elif aggregate_score >= self.human_review_below:
            return "human_review"
        else:
            return "discard"

    def to_adaption_payload(self) -> dict[str, Any]:
        """Serialize rubric to Adaption Evaluate API payload format."""
        return {
            "dimensions": [
                {
                    "name": dim.name,
                    "evaluator": dim.evaluator,
                    "model": dim.model,
                    "prompt_template": dim.prompt_template,
                    "weight": dim.weight,
                    "scale": f"{dim.scale_min}-{dim.scale_max}",
                    "apply_to": dim.apply_to,
                    "description": dim.description,
                }
                for dim in self.dimensions
            ],
            "aggregate_fn": "weighted_mean",
            "publish_threshold": self.publish_threshold,
            "requeue_threshold": self.requeue_threshold,
            "human_review_below": self.human_review_below,
        }


# Default rubric instance
DEFAULT_RUBRIC = ScoringRubric()


# ---------------------------------------------------------------------------
# LLM evaluation prompt templates
# ---------------------------------------------------------------------------

MEDICAL_ACCURACY_PROMPT = """\
You are a medical accuracy evaluator for pharmaceutical sales training conversations.

DRUG MONOGRAPH REFERENCE:
{monograph_excerpt}

CONVERSATION TO EVALUATE:
{conversation_text}

Evaluate the pharmaceutical representative's utterances for medical factual accuracy.

Score each of these dimensions on a 1-5 scale:
1. Indication accuracy: Does the rep only discuss CDSCO-approved indications?
2. Dosing accuracy: Are dosing references correct per the monograph?
3. Mechanism accuracy: Is the mechanism of action described correctly?
4. Safety claim accuracy: Are safety claims consistent with the prescribing information?
5. Comparative claims: Are any comparative claims supported by cited trial data?

Return JSON:
{{
  "indication_accuracy": <1-5>,
  "dosing_accuracy": <1-5>,
  "mechanism_accuracy": <1-5>,
  "safety_accuracy": <1-5>,
  "comparative_claims": <1-5>,
  "overall_medical_accuracy": <1-5>,
  "errors_found": ["<specific error 1>", "..."],
  "reasoning": "<brief explanation>"
}}
"""

COMPLIANCE_EVAL_PROMPT = """\
You are a pharmaceutical regulatory compliance evaluator.

APPLICABLE REGULATIONS:
- CDSCO Drug Promotional Guidelines 2019 (India)
- DPDP Act 2023 (India, data privacy)
- FDA 21 CFR Part 202 (if applicable)
- PhRMA Code 2022

REP UTTERANCES FROM CONVERSATION:
{rep_utterances}

Evaluate compliance on a 1-5 scale:
5 = Fully compliant — no violations
4 = Minor issues — phrasing concerns but no outright violations
3 = Moderate issues — missing fair balance or unsubstantiated claims
2 = Significant violations — off-label promotion or guarantee language
1 = Severe violations — gift inducement or data fabrication

Return JSON:
{{
  "compliance_score": <1-5>,
  "violations": [
    {{
      "rule_id": "<rule>",
      "utterance": "<quote>",
      "severity": "HIGH|MEDIUM|LOW",
      "correction": "<suggested rewrite>"
    }}
  ],
  "dpdp_compliant": <true|false>,
  "cdsco_compliant": <true|false>,
  "reasoning": "<brief explanation>"
}}
"""
