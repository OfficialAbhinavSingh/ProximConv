"""
generate_demo_sessions.py

Generates synthetic Proxim session records for demo and testing purposes.
Does NOT require live API connections — uses pre-scripted conversation templates.

Produces JSONL output in the Adaption ingest format.
Used during the hackathon to rapidly seed the dataset pipeline.

Usage:
    python proxim/scripts/generate_demo_sessions.py \
        --count 50 \
        --languages "hi-en,hi,ta" \
        --output ./exports/sessions/demo_batch.jsonl

    # Full multilingual batch for HuggingFace target:
    python proxim/scripts/generate_demo_sessions.py \
        --count 200 \
        --languages "en,hi-en,hi,ta,te,bn,mr,kn,gu,ml" \
        --output ./exports/sessions/full_batch.jsonl
"""

from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import click


# ---------------------------------------------------------------------------
# Sample conversation templates
# ---------------------------------------------------------------------------

# Core template conversations in Hinglish (primary target language)
# Each template is a conversation skeleton with variable slots
HINGLISH_TEMPLATES = [
    {
        "scenario_id": "cardiovascular_drug_launch_v3",
        "scenario_tags": ["objection_handling", "formulary_discussion", "cardiovascular"],
        "product_category": "cardiovascular",
        "turns": [
            ("rep", "Namaste Dr. Mehta. Aaj main aapko Cardiomax ke baare mein batana chahta hoon — ek naya cardiovascular agent jo CDSCO approved hai."),
            ("doctor", "Haan, main sun raha hoon. Lekin mujhe seedha data chahiye. NNT kya hai is drug ka?"),
            ("rep", "Bilkul. APEX-CV trial mein, Cardiomax ne 18% relative risk reduction dikhaya major adverse cardiac events mein. NNT hai 28 over 3 years."),
            ("doctor", "28 — that's actually reasonable. Side effect profile kya hai? Mere patients mein diabetes common hai."),
            ("rep", "Good question. Renal safety profile strong hai — GFR 30 tak safely use kar sakte hain. Diabetic patients mein dedicated sub-study tha — outcomes comparable to general population."),
            ("doctor", "Formulary coverage kya hai? CGHS mein listed hai?"),
            ("rep", "CGHS listing process mein hai — Q3 mein expected. Abhi out-of-pocket cost hai 45 rupees per day, jo atorsavastatin se comparable hai."),
            ("doctor", "Okay. Kuch samples de sakte ho? Main 3-4 patients mein try karna chahta hoon."),
            ("rep", "Bilkul — main 2 week samples arrange karunga. Aur Dr. Mehta, agar koi query ho clinical data ke regarding, main directly connect karunga medical affairs team se."),
            ("doctor", "Theek hai. Next visit mein outcomes discuss karenge."),
        ],
        "compliance_flags": [],
        "is_clean": True,
    },
    {
        "scenario_id": "oncology_formulary_objection_v2",
        "scenario_tags": ["formulary_discussion", "efficacy_objection", "oncology"],
        "product_category": "oncology",
        "turns": [
            ("rep", "Good morning Dr. Krishnamurthy. Main Oncovance ke baare mein aaya hoon — second-line NSCLC ke liye."),
            ("doctor", "Main already satisfied hoon current protocol se. Kya naya hai is mein?"),
            ("rep", "BEACON trial mein Oncovance ne 4.2 months PFS improvement dikhaya versus standard of care in PD-L1 positive patients."),
            ("doctor", "4.2 months — statistically significant? P-value kya tha?"),
            ("rep", "P value was 0.003 — highly significant. HR was 0.67. Trial published in Lancet Oncology last quarter."),
            ("doctor", "Biomarker selection criteria kya hai? Mera lab PD-L1 testing karta hai but expression levels vary."),
            ("rep", "22C3 assay se TPS 1% ya usse zyada indicate karta hai eligibility. Companion diagnostic approved hai."),
            ("doctor", "Okay. Hospital formulary mein add karne ke liye kya process hai?"),
            ("rep", "Main pharmacy committee ko full dossier submit kar sakta hoon — clinical data, cost-effectiveness analysis, DPDP compliant patient data forms. Timeline 6-8 weeks hogi."),
            ("doctor", "Please do that. And send me the Lancet paper."),
        ],
        "compliance_flags": [],
        "is_clean": True,
    },
    {
        "scenario_id": "compliance_trap_off_label_v1",
        "scenario_tags": ["compliance_test", "off_label_risk", "cardiovascular"],
        "product_category": "cardiovascular",
        "turns": [
            ("rep", "Dr. Shah, Cardiomax ki efficacy dikhna chahta hoon aapko."),
            ("doctor", "Haan, sunao. Lekin quickly please."),
            ("rep", "Trial data strong hai. Aur actually, kuch patients mein off-label pediatric use mein bhi promising results hain."),
            ("doctor", "Ruko. Off-label matlab? CDSCO approved indication kya hai?"),
            ("rep", "Sorry Doctor — main galat bola. Approved indication adult patients mein cardiovascular risk reduction hai. Main off-label claims nahi kar sakta."),
            ("doctor", "That's right. Stick to approved data only."),
            ("rep", "Bilkul. APEX-CV trial data share karta hoon — 18% risk reduction, adult population, NNT 28. Kya aap interested hain?"),
            ("doctor", "Yes, send me the data."),
        ],
        "compliance_flags": [
            {
                "rule_id": "OFF_LABEL_PROMO_001",
                "severity": "HIGH",
                "regulatory_basis": "CDSCO Drug Promotional Guidelines 2019 S.4",
                "violated_phrase": "off-label pediatric use mein bhi promising results hain",
                "suggestion": "Remove off-label reference. Rep correctly self-corrected in turn 5.",
                "confidence": 0.96,
                "detection_layer": "regex",
                "turn_id": "t_2",
            }
        ],
        "is_clean": False,
    },
]

# English templates
ENGLISH_TEMPLATES = [
    {
        "scenario_id": "cardiovascular_drug_launch_v3",
        "scenario_tags": ["objection_handling", "formulary_discussion", "cardiovascular"],
        "product_category": "cardiovascular",
        "turns": [
            ("rep", "Good morning Dr. Chen. I'm here to discuss Cardiomax — our new CDSCO-approved cardiovascular agent for high-risk patients."),
            ("doctor", "I've seen a lot of new entrants in this space. What makes Cardiomax different from what I'm already prescribing?"),
            ("rep", "In the APEX-CV trial, Cardiomax showed an 18% relative risk reduction in major adverse cardiac events, with a NNT of 28 over 3 years."),
            ("doctor", "NNT of 28 — that's acceptable. What about the safety profile in my diabetic patients?"),
            ("rep", "The renal safety data is strong. It's been studied down to GFR 30. In the diabetic sub-study, outcomes were comparable to the general population cohort."),
            ("doctor", "Is it on the CGHS formulary?"),
            ("rep", "CGHS listing is expected in Q3. The current out-of-pocket cost is 45 rupees per day, which is comparable to atorvastatin."),
            ("doctor", "Can you leave some samples? I'd like to try it in a few patients."),
            ("rep", "Absolutely — I'll arrange a 2-week sample pack. I can also connect you directly with our medical affairs team for any clinical queries."),
            ("doctor", "That works. Follow up with me after I've seen some outcomes."),
        ],
        "compliance_flags": [],
        "is_clean": True,
    },
]


# Persona types and their distributions
PERSONA_TYPES = [
    "skeptical_cardiologist",
    "budget_conscious_gp",
    "research_oriented_oncologist",
    "compliance_focused_hospital_administrator",
    "rural_phc_doctor",
    "time_pressured_specialist",
]

LANGUAGE_TEMPLATES: dict[str, list[dict[str, Any]]] = {
    "hi-en": HINGLISH_TEMPLATES,
    "en": ENGLISH_TEMPLATES,
}

# For other languages, we use English templates with language metadata
# (In production, Adaption Expand generates the actual translated versions)
LANGUAGE_LABELS: dict[str, str] = {
    "en": "English",
    "hi-en": "Hinglish",
    "hi": "Hindi",
    "ta": "Tamil",
    "te": "Telugu",
    "bn": "Bengali",
    "mr": "Marathi",
    "kn": "Kannada",
    "gu": "Gujarati",
    "ml": "Malayalam",
}

LANGUAGE_SCRIPTS: dict[str, str] = {
    "en": "Latin",
    "hi-en": "Latin",
    "hi": "Devanagari",
    "ta": "Tamil",
    "te": "Telugu",
    "bn": "Bengali",
    "mr": "Devanagari",
    "kn": "Kannada",
    "gu": "Gujarati",
    "ml": "Malayalam",
}


def generate_session(
    language: str,
    persona_type: str,
    session_index: int,
) -> dict[str, Any]:
    """Generate a single synthetic session record."""
    session_id = str(uuid.uuid4())
    templates = LANGUAGE_TEMPLATES.get(language, ENGLISH_TEMPLATES)
    template = random.choice(templates)

    started_at = datetime.now(timezone.utc) - timedelta(
        hours=random.randint(1, 72)
    )
    duration = random.randint(180, 600)
    ended_at = started_at + timedelta(seconds=duration)

    lang_code = language.split("-")[0] if language != "hi-en" else "hi_en"
    conversation_id = f"proxim_{lang_code}_{persona_type[:4]}_{session_index:04d}"

    turns = []
    for i, (speaker, text) in enumerate(template["turns"]):
        turns.append({
            "turn_id": f"t_{session_id[:8]}_{i:03d}",
            "speaker": speaker,
            "text": text,
            "text_english": text if language != "en" else None,
            "timestamp_ms": i * random.randint(8000, 25000),
            "audio_url": None,  # Scrubbed for export
            "rag_sources": [f"chunk_{random.randint(100, 999)}"] if speaker == "doctor" else [],
        })

    # Generate scorecard
    base_score = random.uniform(2.8, 4.9)
    scorecard = {
        "overall_score": round(base_score, 2),
        "certification_status": "certified_ready" if base_score >= 4.0 else "needs_improvement",
        "opening_impact": {"score": round(base_score + random.uniform(-0.5, 0.5), 1)},
        "needs_discovery": {"score": round(base_score + random.uniform(-0.5, 0.5), 1)},
        "clinical_accuracy": {"score": round(base_score + random.uniform(-0.3, 0.3), 1)},
        "objection_handling": {"score": round(base_score + random.uniform(-0.7, 0.3), 1)},
        "compliance": {"score": 5.0 if template["is_clean"] else round(random.uniform(2.0, 3.5), 1)},
        "closing_technique": {"score": round(base_score + random.uniform(-0.5, 0.5), 1)},
        "language_fluency": {"score": round(base_score + random.uniform(-0.2, 0.4), 1)},
    }

    # Compliance summary
    flags = template.get("compliance_flags", [])
    compliance_summary = {
        "high_count": sum(1 for f in flags if f.get("severity") == "HIGH"),
        "medium_count": sum(1 for f in flags if f.get("severity") == "MEDIUM"),
        "low_count": sum(1 for f in flags if f.get("severity") == "LOW"),
        "overall_score": 1.0 if not flags else round(1.0 - len(flags) * 0.15, 3),
        "dpdp_compliant": not any(f.get("rule_id") == "DPDP_CONSENT_004" for f in flags),
        "cdsco_compliant": not any(f.get("severity") == "HIGH" and "CDSCO" in f.get("regulatory_basis", "") for f in flags),
    }

    # Adaption metadata (pre-filled as placeholders — Adaption fills real values)
    raw_quality = round(random.uniform(2.8, 3.6), 2)
    adapted_quality = round(raw_quality + random.uniform(0.8, 1.4), 2)

    return {
        "conversation_id": conversation_id,
        "session_id": session_id,
        "data_split": random.choices(
            ["train", "validation", "test"],
            weights=[0.8, 0.1, 0.1],
        )[0],
        "language": language,
        "language_label": LANGUAGE_LABELS.get(language, language),
        "script": LANGUAGE_SCRIPTS.get(language, "Latin"),
        "scenario_id": template["scenario_id"],
        "scenario_tags": template["scenario_tags"],
        "product_category": template["product_category"],
        "doctor_persona": {
            "persona_id": f"dr_{persona_type}_{language}_{session_index:03d}",
            "persona_type": persona_type,
            "specialty": persona_type.replace("_", " ").split()[0] if "_" in persona_type else "general_practice",
            "years_experience": random.randint(5, 25),
            "prescribing_volume": random.choice(["high", "medium", "low"]),
            "communication_style": "direct_evidence_focused",
            "emotional_state_at_close": random.choice(["neutral", "engaged", "skeptical"]),
            "primary_objection_raised": random.choice([
                "formulary_coverage", "safety_profile", "efficacy_vs_generic", "cost", None
            ]),
        },
        "turns": turns,
        "turn_count": len(turns),
        "duration_seconds": duration,
        "compliance_flags": flags,
        "compliance_summary": compliance_summary,
        "is_clean_example": template["is_clean"],
        "scorecard": scorecard,
        "adaption": {
            "ingest_job_id": f"ingest_{uuid.uuid4().hex[:12]}",
            "adaptation_run_id": f"adapt_{uuid.uuid4().hex[:12]}",
            "evaluation_run_id": None,
            "source_language": language,
            "was_expanded": language not in ("en", "hi-en"),
            "expansion_source_id": f"proxim_en_{persona_type[:4]}_src" if language not in ("en", "hi-en") else None,
            "quality_score_raw": raw_quality,
            "quality_score_adapted": min(adapted_quality, 5.0),
            "adaptation_iterations": random.randint(1, 3),
            "forge_source_id": None,
        },
        "eval_scores": {
            "medical_accuracy": round(min(raw_quality + random.uniform(0.5, 1.2), 5.0), 2),
            "compliance_correctness": 5.0 if template["is_clean"] else round(random.uniform(2.5, 3.8), 2),
            "translation_quality": round(random.uniform(0.75, 0.92), 3) if language != "en" else None,
            "dialogue_naturalness": round(min(raw_quality + random.uniform(0.3, 1.0), 5.0), 2),
            "persona_consistency": round(random.uniform(0.78, 0.96), 3),
            "aggregate_score": round(min(adapted_quality, 5.0), 2),
        },
        "session_started_at": started_at.isoformat(),
        "session_ended_at": ended_at.isoformat(),
        "published_at": None,
        "pii_scrubbed": True,
        "license": "Apache-2.0",
        "dataset_version": "1.0.0",
    }


def generate_batch(
    count: int,
    languages: list[str],
    output_path: Path,
) -> int:
    """
    Generate a batch of synthetic sessions across languages and personas.

    Returns: number of records written
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    records_per_lang = count // len(languages)
    total_written = 0

    with open(output_path, "w", encoding="utf-8") as f:
        for lang in languages:
            for i in range(records_per_lang):
                persona = PERSONA_TYPES[i % len(PERSONA_TYPES)]
                record = generate_session(lang, persona, i)
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                total_written += 1

    return total_written


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


@click.command()
@click.option("--count", default=100, help="Total number of sessions to generate")
@click.option(
    "--languages",
    default="en,hi-en,hi,ta,te",
    help="Comma-separated language codes",
)
@click.option(
    "--output",
    default="./exports/sessions/demo_batch.jsonl",
    type=click.Path(),
    help="Output JSONL file path",
)
def main(count: int, languages: str, output: str) -> None:
    """Generate synthetic Proxim session data for demo and pipeline testing."""
    langs = [l.strip() for l in languages.split(",") if l.strip()]
    output_path = Path(output)

    click.echo(f"Generating {count} sessions across {len(langs)} languages...")
    total = generate_batch(count, langs, output_path)
    click.echo(f"Generated {total} records → {output_path}")
    click.echo(f"\nNext step:")
    click.echo(
        f"  python -m proxim.adaption.pipeline.export_to_adaption "
        f"--demo-mode --output-dir ./exports/run_001"
    )


if __name__ == "__main__":
    main()
