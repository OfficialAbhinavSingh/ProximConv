# CLAUDE.md — Proxim: Multilingual Pharma Rep Training Platform

## Project Overview

Proxim is a voice-AI roleplay platform for pharmaceutical sales representative training. Reps practice live conversations with synthetic doctor personas, receive real-time compliance monitoring, and get post-call coaching feedback. Every conversation is a labeled training data point that feeds into Adaption's Adaptive Data platform to create `ProximConv` — the world's first open multilingual pharma-HCP conversation dataset with compliance annotations.

**Hackathon Track:** HackIndia — Adaption Adaptive Data track  
**Core Thesis:** Proxim is a data generation engine. Every simulated doctor-rep conversation is a training example. Every compliance flag is an annotation. Every scorecard is a structured eval label.

**Target Dataset:** `ProximConv: Multilingual Pharma-HCP Conversation Dataset with Compliance Annotations`  
**HuggingFace Repo:** `proxim-ai/pharma-roleplay-multilingual`  
**License:** Apache 2.0

---

## Architecture Overview

```
Frontend (Next.js 14)
  └── Voice Interface (Deepgram STT + ElevenLabs TTS)
  └── Avatar Engine (D-ID / HeyGen)
  └── Session Dashboard (real-time scoring + compliance alerts)
          |
          | WebSocket / REST
          v
LLM Orchestration Layer (LangGraph StateGraph)
  └── Doctor Persona Agent      — GPT-4o / Claude 3.5 Sonnet
  └── Compliance Monitor Agent  — GPT-4o-mini + rule engine (async/out-of-band)
  └── Coaching Agent            — GPT-4o (post-call)
  └── Agent Orchestrator        — LangGraph session context bus
          |
          v
Adaption Adaptive Data Integration Layer
  └── Dataset Adaptation Agent  — ingest → adapt → evaluate → export
  └── Adaption API Gateway      — POST /ingest, /adapt, /evaluate; GET /export
          |
          v
Dataset Pipeline (INGEST → ADAPT → EVALUATE → EXPORT)
  └── Raw JSONL conversations → Adaption Platform (242 languages)
  └── Quality-gated publishing → HuggingFace Hub / Kaggle
          |
          v
Infrastructure
  └── PostgreSQL (sessions, scores, compliance)
  └── Pinecone (medical KB RAG)
  └── Redis (cache, pub-sub, compliance alerts)
  └── S3/R2 (audio, transcripts, exports)
  └── Kafka (event bus: session events, utterance events)
```

---

## Proposed Directory Structure

```
proxim-agents/
├── CLAUDE.md
├── README.md
├── .env.example
├── docker-compose.yml
├── pyproject.toml
├── requirements.txt
│
├── frontend/                          # Next.js 14 App Router
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── page.tsx                   # Landing / rep login
│   │   ├── session/
│   │   │   ├── [sessionId]/page.tsx   # Live roleplay session
│   │   │   └── debrief/page.tsx       # Post-call coaching report
│   │   └── dashboard/page.tsx         # Rep performance history
│   ├── components/
│   │   ├── VoiceInterface.tsx         # Deepgram STT + ElevenLabs TTS
│   │   ├── AvatarStream.tsx           # D-ID avatar WebRTC stream
│   │   ├── ComplianceOverlay.tsx      # Real-time compliance alerts
│   │   ├── ScorecardPanel.tsx         # Live scoring display
│   │   └── LanguageSelector.tsx       # Locale picker
│   ├── lib/
│   │   ├── deepgram.ts
│   │   ├── elevenlabs.ts
│   │   └── socket.ts
│   └── public/
│
├── backend/                           # Python 3.12 / FastAPI
│   ├── main.py                        # FastAPI app entrypoint
│   ├── config.py                      # Pydantic Settings (env vars)
│   │
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── orchestrator.py            # LangGraph StateGraph session manager
│   │   ├── doctor_persona_agent.py    # Doctor simulation agent
│   │   ├── compliance_monitor_agent.py# Async compliance checker
│   │   ├── coaching_agent.py          # Post-call analysis
│   │   └── dataset_adaptation_agent.py# Adaption API orchestrator
│   │
│   ├── api/
│   │   ├── sessions.py                # Session CRUD endpoints
│   │   ├── adaption_webhook.py        # Webhook receiver from Adaption
│   │   └── export.py                  # Dataset export endpoints
│   │
│   ├── models/
│   │   ├── session.py                 # SQLAlchemy session models
│   │   ├── compliance.py              # ComplianceEvent model
│   │   └── adaption.py                # Pydantic models for Adaption API
│   │
│   ├── services/
│   │   ├── rag_service.py             # Pinecone medical KB retrieval
│   │   ├── tts_service.py             # ElevenLabs wrapper
│   │   ├── stt_service.py             # Deepgram wrapper
│   │   └── adaption_client.py         # Adaption REST API client
│   │
│   └── db/
│       ├── database.py                # SQLAlchemy async engine
│       └── migrations/                # Alembic migrations
│
├── dataset_pipeline/                  # Standalone async worker
│   ├── pipeline.py                    # Main pipeline entrypoint (Celery/ARQ)
│   ├── ingest.py                      # Raw session → Adaption ingest
│   ├── adapt.py                       # POST /adapt with language config
│   ├── evaluate.py                    # POST /evaluate + routing logic
│   ├── export.py                      # GET /export + HuggingFace push
│   ├── export_to_adaption.py          # export_to_adaption() canonical function
│   └── dataset_card_template.jinja2   # HuggingFace README.md template
│
├── personas/                          # Doctor persona definitions
│   ├── skeptical_cardiologist.yaml
│   ├── budget_conscious_gp.yaml
│   ├── research_oriented_oncologist.yaml
│   ├── compliance_hospital_admin.yaml
│   ├── rural_phc_doctor.yaml
│   └── time_pressured_specialist.yaml
│
├── compliance_rules/                  # Regulatory rule engine
│   ├── rules.yaml                     # Master rule definitions
│   ├── fda_rules.yaml                 # 21 CFR Part 202
│   ├── dpdp_rules.yaml                # India DPDP Act 2023
│   ├── ema_rules.yaml                 # EU EMA guidelines
│   └── cdsco_rules.yaml               # India CDSCO drug labeling
│
├── knowledge_base/                    # Medical KB for RAG
│   ├── ingest_kb.py                   # Chunk + embed → Pinecone
│   ├── drug_monographs/               # FDA label text (raw PDFs)
│   └── clinical_trials/               # PubMed abstracts
│
└── scripts/
    ├── generate_conversations.py      # Bulk conversation generation (hackathon)
    ├── forge_pdf_to_qa.py             # Adaption Forge: PDF → structured Q&A
    ├── publish_huggingface.py         # Push dataset to HF Hub
    └── seed_personas.py               # Load persona YAMLs into DB
```

---

## Key Files and What They Do

| File | Purpose |
|------|---------|
| `backend/agents/orchestrator.py` | LangGraph StateGraph; manages session state, routes turns between agents |
| `backend/agents/doctor_persona_agent.py` | Simulates doctor using persona YAML + RAG; drives conversation |
| `backend/agents/compliance_monitor_agent.py` | Async listener on Kafka `rep_utterance_events`; emits ComplianceEvents |
| `backend/agents/coaching_agent.py` | Triggered on `session.ended` Kafka event; generates scorecard + debrief |
| `backend/agents/dataset_adaptation_agent.py` | Orchestrates full ingest→adapt→evaluate→export loop via Adaption API |
| `backend/services/adaption_client.py` | httpx async client for all Adaption REST calls with tenacity retry |
| `dataset_pipeline/export_to_adaption.py` | Canonical `export_to_adaption()` function; converts session logs to JSONL → uploads |
| `compliance_rules/dpdp_rules.yaml` | India DPDP Act 2023 compliance rules (novel; no public dataset exists) |
| `personas/*.yaml` | Doctor persona definitions: emotional state machine, objection bank, specialty |
| `scripts/forge_pdf_to_qa.py` | Uses Adaption Forge to convert CDSCO/DPDP PDFs → structured Q&A pairs |
| `scripts/generate_conversations.py` | Automated bulk generation for hackathon dataset (target: 1000-2000 conversations) |

---

## Development Commands

### Setup

```bash
# Clone and install
git clone <repo>
cd proxim-agents

# Python backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Frontend
cd frontend
npm install

# Start infrastructure (Postgres, Redis, Kafka)
docker-compose up -d postgres redis kafka

# Run DB migrations
cd backend
alembic upgrade head

# Seed persona data
python scripts/seed_personas.py
```

### Running the Application

```bash
# Backend API (from /backend)
uvicorn main:app --reload --port 8000

# Dataset pipeline worker (from /dataset_pipeline)
celery -A pipeline worker --loglevel=info

# Frontend (from /frontend)
npm run dev

# Full stack
docker-compose up
```

### Dataset Pipeline

```bash
# Generate bulk conversations for hackathon
python scripts/generate_conversations.py --count 1000 --languages en,hi-en,hi,ta,te

# Run Forge on regulatory PDFs (Adaption Forge feature — use this in demo)
python scripts/forge_pdf_to_qa.py --input knowledge_base/cdsco_labeling_guidelines.pdf
python scripts/forge_pdf_to_qa.py --input knowledge_base/dpdp_act_2023.pdf

# Run full ingest → adapt → evaluate → export pipeline
python dataset_pipeline/pipeline.py --run-full

# Export to HuggingFace (requires HF_TOKEN)
python scripts/publish_huggingface.py --repo proxim-ai/pharma-roleplay-multilingual

# Check dataset quality metrics
python dataset_pipeline/evaluate.py --batch-id <batch_id>
```

### Testing

```bash
# Run all tests
pytest backend/tests/ -v

# Test compliance rules specifically
pytest backend/tests/test_compliance_rules.py -v

# Test Adaption API client (requires ADAPTION_API_KEY)
pytest backend/tests/test_adaption_client.py -v

# Lint
ruff check backend/
mypy backend/
```

---

## Environment Variables

```bash
# .env (copy from .env.example)

# LLM APIs
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...

# Voice APIs
DEEPGRAM_API_KEY=...
ELEVENLABS_API_KEY=...

# Avatar
DID_API_KEY=...

# Adaption Adaptive Data (CRITICAL — demo requires this)
ADAPTION_API_KEY=...
ADAPTION_API_BASE_URL=https://api.adaption.ai/v1
ADAPTION_WEBHOOK_SECRET=...
ADAPTION_GLOSSARY_ID=pharma_terms_v3

# Vector DB
PINECONE_API_KEY=...
PINECONE_ENVIRONMENT=...
PINECONE_INDEX_NAME=proxim-medical-kb

# Database
DATABASE_URL=postgresql+asyncpg://proxim:proxim@localhost:5432/proxim
REDIS_URL=redis://localhost:6379/0
KAFKA_BOOTSTRAP_SERVERS=localhost:9092

# Storage
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
S3_BUCKET_NAME=proxim-sessions

# HuggingFace (for dataset publishing)
HF_TOKEN=hf_...
HF_DATASET_REPO=proxim-ai/pharma-roleplay-multilingual

# Kaggle (optional)
KAGGLE_USERNAME=...
KAGGLE_KEY=...

# App Config
ENVIRONMENT=development
LOG_LEVEL=INFO
SESSION_TTL_HOURS=4
COMPLIANCE_ALERT_LATENCY_MS=200
```

---

## Adaption API Integration

### Required Adaption Features (Non-Negotiable for Demo)

1. **Forge** — Convert CDSCO drug label PDFs and DPDP Act 2023 PDF into structured training data. This is Adaption's newest feature; using it signals deep product knowledge.
2. **Expand (242-language)** — Expand English/Hinglish seed conversations to Tamil, Telugu, Bengali, Marathi, Kannada at minimum. Show language distribution in HuggingFace dataset card.
3. **Blueprint** — Define dataset spec encoding safety constraints: no off-label claims, required regulatory disclosures, proportional persona representation.
4. **Python SDK programmatically** — All Adaption calls must be in code, not just the web UI. Judges will check for `datasets.upload_file()`, `adapt`, `evaluate`, `export` calls.
5. **Evaluate stage output** — Show quality scores (win rates, before/after delta) in demo. The "82% quality increase" claim must be demonstrated with your data.

### Core API Calls

```python
# backend/services/adaption_client.py

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

class AdaptionClient:
    base_url = settings.ADAPTION_API_BASE_URL

    # Ingest raw Proxim sessions
    async def ingest(self, records: list[dict]) -> str:
        response = await self.http.post("/ingest", json={
            "source_id": "proxim_session",
            "data": records,
            "schema": "pharma_roleplay_v2",
            "domain_tags": ["healthcare", "pharma", "HCP_interaction"]
        })
        return response.json()["ingest_job_id"]

    # Expand to Indian languages
    async def adapt(self, record_ids: list[str], target_languages: list[str]) -> str:
        response = await self.http.post("/adapt", json={
            "record_ids": record_ids,
            "target_languages": target_languages,  # ["ta-IN", "te-IN", "bn-IN", ...]
            "domain": "pharmaceutical_sales",
            "glossary_id": settings.ADAPTION_GLOSSARY_ID,
            "preserve_fields": ["compliance_flags", "medical_claims"],
            "style_config": {"formality": "high", "regional_norms": True}
        })
        return response.json()["adaptation_job_id"]

    # Evaluate dataset quality
    async def evaluate(self, dataset_version_id: str) -> dict:
        response = await self.http.post("/evaluate", json={
            "batch_id": f"eval_{dataset_version_id}",
            "rubric": {
                "dimensions": [
                    {"name": "medical_accuracy", "weight": 0.35, "model": "gpt-4o"},
                    {"name": "compliance",        "weight": 0.30},
                    {"name": "naturalness",       "weight": 0.20, "model": "comet"},
                    {"name": "diversity",         "weight": 0.15}
                ],
                "publish_threshold": 4.0,
                "requeue_threshold": 3.0
            },
            "webhook_url": f"{settings.API_BASE_URL}/adaption/webhook/eval_complete"
        })
        return response.json()

    # Export to HuggingFace-compatible format
    async def export(self, version_id: str) -> str:
        response = await self.http.get(f"/export?version={version_id}&format=hf_datasets")
        return response.json()["download_url"]
```

### export_to_adaption() — Canonical Pipeline Function

```python
# dataset_pipeline/export_to_adaption.py

async def export_to_adaption(session_ids: list[str]) -> dict:
    """
    Convert Proxim conversation logs to JSONL and upload to Adaption.
    This is the core data flywheel function — runs after every session batch.
    """
    records = []
    for session_id in session_ids:
        session = await fetch_session(session_id)
        records.append({
            "conversation_id": f"proxim_{session.language}_{session.persona}_{session_id}",
            "language": session.language,          # BCP-47 code e.g. "hi-en"
            "language_label": session.language_label,  # "Hinglish"
            "doctor_persona": session.persona_id,
            "product_scenario": session.scenario_id,
            "turns": [
                {"speaker": t.role, "text": t.text, "timestamp": t.timestamp_ms}
                for t in session.turns
            ],
            "compliance_flags": {
                "off_label_claim_detected": session.compliance.off_label,
                "required_disclosure_present": session.compliance.disclosure_present,
                "dpdp_consent_language": session.compliance.dpdp_consent,
                "overall_compliance_score": session.compliance.score
            },
            "scorecard": session.scorecard.dict(),
        })

    # Upload via Adaption SDK
    ingest_job_id = await adaption_client.ingest(records)
    return {"ingest_job_id": ingest_job_id, "record_count": len(records)}
```

---

## Agent Definitions and Roles

### Doctor Persona Agent
- **Framework:** LangGraph node within session StateGraph
- **Model:** GPT-4o (primary), Claude 3.5 Sonnet (fallback)
- **Input:** Persona YAML + conversation history + RAG chunks (Pinecone)
- **Output:** Doctor dialogue response (streamed → ElevenLabs TTS)
- **Key feature:** Emotional state machine — transitions from `neutral` to `skeptical`/`engaged`/`dismissive` based on rep behavior
- **Adaptive difficulty:** Increases objection frequency based on rep's historical performance

### Compliance Monitor Agent
- **Framework:** Async Kafka consumer (NOT in main LangGraph graph — runs out-of-band)
- **Model:** GPT-4o-mini + DistilBERT classifier + regex rule engine (3-layer detection)
- **Trigger:** Every `rep_utterance_events` Kafka message
- **Output:** `ComplianceEvent` with `rule_id`, `severity`, `regulatory_basis`, `suggestion`
- **Latency target:** Alert reaches UI within 200ms of utterance
- **Storage:** Append-only audit log in S3 with SHA-256 hash chain

### Coaching Agent
- **Framework:** LangGraph node triggered by `session.ended` Kafka event
- **Model:** GPT-4o
- **Input:** Full transcript + compliance events + rep's last 10 session history
- **Output:** Scorecard (7 dimensions) + top 3 improvement areas + next session recommendation
- **Rubric dimensions:** Opening impact, Needs discovery, Clinical accuracy, Objection handling, Compliance, Closing technique, Language fluency

### Dataset Adaptation Agent
- **Framework:** Standalone Celery/ARQ async worker
- **Trigger:** Nightly batch job + real-time trigger for high-value sessions
- **State machine:** IDLE → INGESTING → ADAPTING → EVALUATING → [PUBLISHING | REQUEUE | REVIEW]
- **Functions:** `ingest_session()`, `request_adaptation()`, `evaluate_dataset()`, `export_dataset()`
- **Critical:** This agent is the Adaption API orchestrator — all demo code lives here

---

## Dataset Pipeline Documentation

### ProximConv Dataset Schema

```json
{
  "conversation_id": "proxim_hi_card_001",
  "language": "hi-en",
  "language_label": "Hinglish",
  "doctor_persona": "skeptical_cardiologist",
  "product_scenario": "cardiovascular_drug_launch",
  "turns": [
    {"speaker": "rep", "text": "...", "timestamp": 0},
    {"speaker": "doctor", "text": "...", "timestamp": 12}
  ],
  "compliance_flags": {
    "off_label_claim_detected": false,
    "required_disclosure_present": true,
    "dpdp_consent_language": true,
    "overall_compliance_score": 0.91
  },
  "scorecard": {
    "product_knowledge": 4,
    "objection_handling": 3,
    "empathy_signals": 5,
    "call_structure": 4,
    "certification_status": "certified_ready"
  },
  "adaption_quality_score": 0.87,
  "adaption_run_id": "run_abc123"
}
```

### Target Dataset Composition

**Size:** 1,000–2,000 conversations minimum

**Language split:**
| Language | Target Count |
|----------|-------------|
| Hinglish (hi-en) | 400 |
| English (en) | 300 |
| Hindi (hi) | 150 |
| Tamil (ta) | 100 |
| Telugu (te) | 100 |
| Bengali (bn) | 100 |
| Marathi (mr) | 100 |
| Kannada (kn) | 100 |
| Gujarati (gu) | 75 |
| Malayalam (ml) | 75 |

**Persona split (200 each):**
- Skeptical cardiologist
- Budget-conscious GP
- Research-oriented oncologist
- Compliance-focused hospital administrator
- Rural PHC doctor
- Time-pressured specialist

**Splits:** 80% train / 10% validation / 10% test  
**Evaluation benchmark:** 200 conversations (1 per language × persona) with gold-standard labels

### Pipeline Execution Order

```
1. Generate conversations (scripts/generate_conversations.py)
2. export_to_adaption() — ingest to Adaption platform
3. Forge: ingest CDSCO + DPDP PDFs (scripts/forge_pdf_to_qa.py)
4. Expand to 5+ Indian languages (adapt step with target_languages list)
5. Evaluate batch — get quality scores + routing
6. Re-adapt low-scoring records (naturalness < 3.5)
7. Export to Parquet + push to HuggingFace Hub
8. Show before/after quality delta in demo slides
```

### HuggingFace Dataset Card Requirements

The dataset card (README.md) MUST include:
- `language:` list with all 10+ languages (BCP-47 codes)
- `license: apache-2.0`
- Language distribution table (visual proof of multilingual coverage)
- "Created using Adaptive Data by Adaption (adaptionlabs.ai)" — **required for track submission**
- Compliance annotation schema documentation
- Evaluation benchmark split description

---

## Coding Conventions

### Python (Backend)

- Python 3.12, async-first throughout (use `async def` and `await`)
- Type annotations required on all function signatures (enforced by mypy)
- Pydantic v2 for all data models (request/response schemas, config)
- SQLAlchemy 2.0 async sessions — never use sync ORM in async context
- Use `httpx.AsyncClient` for all external HTTP calls; wrap with `tenacity` retry
- Agent classes inherit from a base `ProximAgent` abstract class
- Compliance rule YAMLs are hot-reloaded without restart — never hardcode rules in Python

```python
# Correct pattern for Adaption API calls
@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10))
async def call_adaption(endpoint: str, payload: dict) -> dict:
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{settings.ADAPTION_API_BASE_URL}{endpoint}",
            json=payload,
            headers={"Authorization": f"Bearer {settings.ADAPTION_API_KEY}"},
            timeout=30.0
        )
        response.raise_for_status()
        return response.json()
```

### TypeScript (Frontend)

- Next.js 14 App Router; all server components by default, `"use client"` only when needed
- Tailwind CSS + shadcn/ui components; no inline styles
- Zustand for session state (compliance alerts, live scores)
- Socket.io for real-time events from backend
- ElevenLabs and Deepgram SDK calls only from server-side API routes (keep API keys off client)

### Persona YAML Convention

```yaml
# personas/skeptical_cardiologist.yaml
persona_id: "dr_skeptical_cardiologist_in"
name: "Dr. Arjun Sharma"           # Synthetic name — no real doctors
specialty: cardiology
language_affinity: ["hi-en", "hi", "en"]
years_experience: 22
communication_style: direct, evidence-focused
emotional_state_machine:
  initial: neutral
  transitions:
    - trigger: unsubstantiated_claim
      state: skeptical
    - trigger: clinical_data_cited
      state: engaged
    - trigger: time_pressure_felt
      state: dismissive
objection_bank:
  - "NNT data doesn't justify switching from the generic."
  - "What's the formulary status on this?"
```

### Compliance Rule YAML Convention

```yaml
# compliance_rules/dpdp_rules.yaml (India DPDP Act 2023)
rules:
  - rule_id: DPDP_CONSENT_001
    description: "Rep must not request or store patient-identifiable data without explicit consent language"
    severity: HIGH
    regulatory_basis: "DPDP Act 2023, Section 6"
    detection:
      layer1_pattern: "patient.*data|personal.*information|share.*records"
      layer2_class: consent_violation
    suggestion: "Remove data collection request; redirect to anonymized outcome discussion"
```

---

## Important Constraints

### Healthcare and Compliance

- **Never store real patient data.** All doctor personas are synthetic. No PHI in any dataset export.
- **Compliance rules are versioned in Git** and hot-reloaded. Never hardcode regulatory rules in Python.
- **Audit logs are immutable.** Compliance events go to append-only S3 with SHA-256 hash chain. Do not modify these records.
- **PII scrub required before any export.** Run `presidio` anonymizer on all transcripts before HuggingFace/Kaggle push.
- **Watermark all published datasets** with a subtle statistical watermark for provenance tracking.
- **DPDP Act 2023 is the priority Indian regulation.** CDSCO drug labeling guidelines apply to product claims. Both have zero public dataset coverage — this gap is core to the pitch.

### Multilingual

- **Never hard-code language strings.** Use BCP-47 codes from a central `SUPPORTED_LANGUAGES` config.
- **Language-specific compliance rules map to different regulatory bodies:** FDA (US), EMA (EU), CDSCO (India), PMDA (Japan). Load correct ruleset based on session language.
- **Tiered adaptation strategy for cost control:**
  - Tier 1 (full cultural localization): en, hi, de, fr, es, ja, ko, zh
  - Tier 2 (domain-adapted MT): remaining major Indian languages
  - Tier 3 (base NLLB-200 translation): long-tail languages
- **Hinglish (hi-en) is a first-class language**, not an afterthought. It is the highest-value target for the Adaption demo.

### Dataset Quality

- **Evaluation-gated publishing only.** Records only enter publish queue after all evaluation thresholds pass. No time-gated releases.
- **Keep train/eval/test splits strictly separated.** The 200-conversation evaluation benchmark must never bleed into training data.
- **Minimum 100 records per language per evaluation batch** for stratified sampling.
- **Aggregate quality score threshold:** publish >= 4.0, requeue >= 3.0, human review < 3.0.

### Adaption Integration

- **Always show programmatic SDK usage in demo** — not the web UI. Judges check for actual code.
- **The Forge feature must be demonstrated** on at least one PDF (CDSCO or DPDP Act). This is Adaption's most differentiated feature.
- **Include `adaption_run_id` in every exported record** for full provenance tracing.
- **Blueprint spec must encode:** no off-label drug claims, required regulatory disclosures, balanced persona distribution.

---

## Running the Full Adaptive Data Pipeline

```bash
# Step 1: Generate seed conversations (automated, hackathon mode)
python scripts/generate_conversations.py \
  --count 500 \
  --languages en,hi-en,hi,ta,te,bn,mr,kn \
  --personas all \
  --output ./data/raw_conversations/

# Step 2: Run Forge on regulatory PDFs (Adaption Forge)
python scripts/forge_pdf_to_qa.py \
  --input knowledge_base/cdsco_labeling_guidelines.pdf \
  --output data/forge_output/cdsco_qa.jsonl

python scripts/forge_pdf_to_qa.py \
  --input knowledge_base/dpdp_act_2023.pdf \
  --output data/forge_output/dpdp_qa.jsonl

# Step 3: Ingest raw conversations to Adaption
python dataset_pipeline/ingest.py \
  --source ./data/raw_conversations/ \
  --wait-for-completion

# Step 4: Expand to additional Indian languages (Adaption Expand)
python dataset_pipeline/adapt.py \
  --target-languages ta-IN,te-IN,bn-IN,mr-IN,kn-IN,gu-IN,ml-IN \
  --preserve-fields compliance_flags,medical_claims \
  --wait-for-webhook

# Step 5: Evaluate dataset quality
python dataset_pipeline/evaluate.py \
  --version latest \
  --show-delta  # Prints before/after quality comparison for demo

# Step 6: Export and publish to HuggingFace
python dataset_pipeline/export.py --version latest --format hf_datasets
python scripts/publish_huggingface.py \
  --repo proxim-ai/pharma-roleplay-multilingual \
  --commit-message "ProximConv v1.0 — HackIndia Adaption Track"
```

### Verifying the Pipeline Worked

```bash
# Check dataset stats
python dataset_pipeline/export.py --stats

# Expected output:
# Total records:     1,247
# Languages:         10 (en, hi-en, hi, ta, te, bn, mr, kn, gu, ml)
# Personas:          6
# Train split:       997
# Validation split:  125
# Test split:        125
# Avg quality score: 4.2 / 5.0
# Compliance pass rate: 91.3%
# Adaption quality lift: +34% vs. raw baseline
```

---

## Quick Reference: Adaption API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/ingest` | POST | Upload raw Proxim conversation JSONL |
| `/adapt` | POST | Trigger language expansion + style adaptation |
| `/evaluate` | POST | Score dataset batch with weighted rubric |
| `/export` | GET | Download adapted dataset (Parquet / HF format) |
| `/status/{job_id}` | GET | Poll job completion |
| `/forge` | POST | Convert unstructured PDF → structured training pairs |
| `/blueprint` | POST | Define dataset quality + safety specification |
| `/glossary/{id}` | GET | Retrieve pharma terminology glossary |

**Webhook:** Adaption calls `POST {API_BASE_URL}/adaption/webhook/eval_complete` when evaluation batch finishes.

---

## Demo Checklist (Hackathon Submission)

- [ ] HuggingFace dataset published with proper dataset card and Adaption credit
- [ ] Forge demonstrated on CDSCO PDF or DPDP Act PDF (code + output visible)
- [ ] Language distribution table in dataset card showing 5+ Indian languages
- [ ] Python SDK integration shown in code: `upload_file` → `adapt` → `evaluate` → `export`
- [ ] Quality score delta shown: raw Proxim conversations vs. Adaption-optimized (before/after comparison)
- [ ] Blueprint spec defined with compliance constraints
- [ ] DPDP Act 2023 compliance flags present in at least one dataset split
- [ ] Evaluation benchmark split (200 conversations) separated from training data
- [ ] `adaption_run_id` present in all exported records
- [ ] Apache 2.0 license on dataset
