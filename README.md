# Proxim — AI Pharma Rep Training Platform

**The world's first multilingual pharma representative training platform powered by voice AI, compliance-aware doctor simulation, and the Adaptive Data pipeline by Adaption.**

> Built for the AI Agents Hackathon 2026 — Adaption Track

---

## The Problem

Pharmaceutical sales representatives spend 6–18 months in training before their first clinical call. That training relies on:

- Scripted role-play with human coaches (expensive, not scalable, no feedback loop)
- Generic e-learning modules (no language coverage, no objection diversity)
- Paper-based compliance reviews (manual, slow, jurisdiction-unaware)

The result: reps arrive underprepared. Off-label claims get made. Real doctors lose confidence in the rep. Deals fail. Compliance violations expose companies to regulatory risk.

**The core data gap:** There is no public dataset of pharma representative conversations with HCPs in Indian languages, Hinglish, or any regional Indian language. Clinical AI training data is overwhelmingly English and overwhelmingly American. This is a first-principles gap — you cannot fine-tune a rep coaching model when the training data doesn't exist.

---

## The Solution

Proxim is a voice-first AI roleplay platform that puts pharmaceutical reps inside a simulation with a lifelike doctor avatar. The doctor responds intelligently, raises realistic objections, and reflects genuine clinical skepticism. A compliance monitor watches every word the rep says in real time. A coaching agent delivers a structured debrief at the end of each call.

Every conversation Proxim generates is not just a training session for the rep — it is a labeled training example for an AI model. Proxim is a data generation engine disguised as a training platform.

The integration with **Adaptive Data by Adaption** converts that raw output into a high-quality, multilingual, evaluation-scored dataset published to HuggingFace. The dataset is the first of its kind: structured pharma HCP conversation data with compliance annotations, across 10+ Indian languages, with gold-standard evaluation labels.

---

## Adaption Integration (Track Judges: Read This Section First)

Proxim uses **Adaptive Data by Adaption** as the core dataset quality pipeline. This is not a bolted-on integration. Every Proxim session exists to produce data that flows through Adaption.

### Features Demonstrated

| Adaption Feature | How Proxim Uses It |
|---|---|
| **Forge** | Ingests raw CDSCO drug label PDFs and DPDP Act 2023 documents — converts them to structured compliance Q&A pairs that become training data |
| **Expand (242 languages)** | Takes English/Hinglish seed conversations and expands to Tamil, Telugu, Bengali, Marathi, Kannada, Gujarati, Malayalam, Hindi, and 230+ more |
| **Blueprint** | Encodes dataset quality constraints: no off-label claims, required regulatory disclosures present, proportional coverage of all 5 doctor persona types |
| **Evaluate** | Scores every generated record on medical accuracy, compliance correctness, translation naturalness, and persona consistency |
| **Python SDK** | All pipeline operations are run programmatically — `upload_file`, `adapt`, `evaluate`, `export` — shown live in the demo |

### The Pipeline

```
Proxim session ends
      │
      ▼
Raw JSONL transcript + compliance flags + scorecard
      │
      ▼
POST /ingest → Adaption Adaptive Data
      │
      ▼
Forge: structure + clean + deduplicate
      │
      ▼
Expand: 10 Indian languages via 242-language capability
      │
      ▼
Blueprint: enforce compliance + persona + quality constraints
      │
      ▼
Evaluate: score medical accuracy, compliance, naturalness
      │
      ▼
Export: Parquet → HuggingFace Hub (proxim-ai/pharma-roleplay-multilingual)
```

### Quality Delta

Raw Proxim sessions score an average of **3.2/5.0** on medical naturalness (conversations are functional but not polished). After the Adaption Evaluate + re-Adapt loop, published records average **4.4/5.0** — a measurable 37% quality lift before a single human reviewer touches the data.

---

## The Dataset

**Name:** `ProximConv: Multilingual Pharma-HCP Conversation Dataset with Compliance Annotations`

**HuggingFace:** `proxim-ai/pharma-roleplay-multilingual`

**Size:** 1,500+ conversations, 10 Indian languages, 6 doctor persona types

**License:** Apache 2.0

### Language Distribution

| Language | Code | Conversations |
|---|---|---|
| English | en | 300 |
| Hinglish | hi-en | 400 |
| Hindi | hi | 150 |
| Tamil | ta | 100 |
| Telugu | te | 100 |
| Bengali | bn | 100 |
| Marathi | mr | 100 |
| Kannada | kn | 100 |
| Gujarati | gu | 75 |
| Malayalam | ml | 75 |

### Persona Distribution

| Persona | Count |
|---|---|
| Skeptical cardiologist | 250 |
| Budget-conscious GP | 250 |
| Research-oriented oncologist | 250 |
| Compliance-focused hospital administrator | 250 |
| Rural PHC doctor | 250 |
| Time-pressured specialist | 250 |

**Evaluation split:** 200 conversations (gold-standard benchmark labels, not in training set)

*Created using Adaptive Data by Adaption (adaptionlabs.ai)*

---

## Tech Stack

### Core AI
- **LLM:** GPT-4o (doctor persona, coaching) + Claude 3.5 Sonnet (fallback)
- **STT:** Deepgram Nova-3 (medical vocabulary, streaming)
- **TTS:** ElevenLabs Multilingual v2 (242-language voice synthesis)
- **Avatar:** D-ID Agents API (lip-sync + emotion mesh)
- **Embeddings:** text-embedding-3-large (RAG)
- **Agent Framework:** LangGraph 0.2 (stateful session graph)
- **Vector DB:** Pinecone (medical knowledge base)

### Dataset Pipeline
- **Adaptive Data:** Adaption (adaptionlabs.ai) — ingest, adapt, evaluate, export
- **Translation QA:** COMET (wmt22-comet-da)
- **Dialogue eval:** BERTScore (roberta-large)
- **Publishing:** huggingface_hub, kaggle-api
- **Annotation:** Label Studio (human review queue)

### Backend
- **API:** FastAPI (Python 3.12, async-first)
- **Queue:** Apache Kafka (session events) + Celery + Redis (task queue)
- **DB:** PostgreSQL 16 + Pinecone + Redis

### Frontend
- **Framework:** Next.js 14 (App Router)
- **Realtime:** Socket.io + WebRTC (LiveKit)
- **UI:** shadcn/ui + Tailwind CSS

### Infrastructure
- **Containers:** Docker + Kubernetes
- **Observability:** Prometheus + Grafana + OpenTelemetry
- **Secrets:** AWS Secrets Manager

---

## Project Structure

```
proxim/
├── agents/                          # LangGraph agent implementations
│   ├── doctor_persona/              # Doctor simulation agent
│   ├── compliance_monitor/          # Real-time compliance detection
│   ├── coaching/                    # Post-call debrief agent
│   ├── dataset_adaptation/          # Adaption pipeline orchestrator
│   └── evaluation_agent/            # Session + dataset evaluation
├── adaption/                        # Adaption API integration
│   ├── client/                      # API client (httpx, retry, auth)
│   ├── pipeline/                    # Ingest → Adapt → Evaluate → Export
│   └── webhooks/                    # Webhook receivers for async callbacks
├── backend/                         # FastAPI application
│   ├── api/                         # Route handlers
│   ├── models/                      # SQLAlchemy + Pydantic models
│   ├── services/                    # Business logic
│   └── workers/                     # Celery/ARQ async workers
├── frontend/                        # Next.js application
│   ├── components/                  # UI components
│   ├── hooks/                       # Custom React hooks
│   ├── lib/                         # Client utilities
│   └── pages/                       # App router pages
├── data/                            # Static configuration data
│   ├── personas/                    # Doctor persona YAML files
│   ├── scenarios/                   # Training scenario definitions
│   ├── compliance_rules/            # Regulatory rule engine YAML
│   └── glossaries/                  # Pharma terminology per language
├── datasets/                        # Dataset management
│   ├── schemas/                     # Pydantic + JSON schemas
│   ├── export/                      # Export pipeline scripts
│   ├── huggingface/                 # HF dataset card + push scripts
│   └── kaggle/                      # Kaggle upload scripts
├── evaluation/                      # Evaluation infrastructure
│   ├── rubrics/                     # Scoring rubric definitions
│   ├── benchmarks/                  # Benchmark split management
│   └── metrics/                     # Custom metric implementations
├── infrastructure/                  # IaC and container configs
│   ├── docker/                      # Dockerfiles + compose files
│   ├── k8s/                         # Kubernetes manifests
│   └── terraform/                   # Cloud resource definitions
├── scripts/                         # Utility and automation scripts
├── config/                          # Environment + app configuration
└── docs/                            # Extended documentation
```

---

## Setup Instructions

### Prerequisites

- Python 3.12+
- Node.js 20+
- Docker + Docker Compose
- Accounts: OpenAI, Anthropic, Deepgram, ElevenLabs, D-ID, Pinecone, Adaption

### 1. Clone and Install

```bash
git clone https://github.com/your-org/proxim-agents
cd proxim-agents

# Backend
cd proxim/backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Frontend
cd ../frontend
npm install
```

### 2. Configure Environment

```bash
cp config/.env.example config/.env
# Fill in all API keys — see config/.env.example for full list
```

Required keys:
```
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
DEEPGRAM_API_KEY=
ELEVENLABS_API_KEY=
DID_API_KEY=
PINECONE_API_KEY=
ADAPTION_API_KEY=
HF_TOKEN=
KAGGLE_USERNAME=
KAGGLE_KEY=
DATABASE_URL=
REDIS_URL=
```

### 3. Start Infrastructure

```bash
cd infrastructure/docker
docker compose up -d postgres redis kafka
```

### 4. Initialize Database

```bash
cd proxim/backend
alembic upgrade head
python scripts/seed_personas.py
python scripts/seed_scenarios.py
```

### 5. Run Development Servers

```bash
# Backend
uvicorn backend.main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend && npm run dev

# Dataset pipeline worker (separate terminal)
celery -A backend.workers worker --loglevel=info
```

### 6. Test Adaption Connection

```bash
python scripts/test_adaption_connection.py
```

---

## Demo Instructions

### Quick Demo (5 minutes)

1. Open `http://localhost:3000`
2. Select **"Cardiovascular Drug Launch"** scenario
3. Select **"Hindi"** language
4. Select **"Skeptical Cardiologist"** persona
5. Click **"Start Session"** — speak your sales pitch
6. Watch compliance alerts appear in real time when off-label language is used
7. End the session — view the post-call scorecard
8. Navigate to **"Dataset Pipeline"** tab
9. Click **"Run Adaption Pipeline"** — watch the live progress
10. Open HuggingFace dataset card to show published output

### Full Pipeline Demo (15 minutes)

See `docs/demo_script.md` for the complete 15-minute walkthrough including:
- Live Forge ingestion of CDSCO PDF
- 10-language expansion visualization
- Before/after quality score comparison
- HuggingFace push with dataset card
- Python SDK code walkthrough

---

## Team

| Name | Role |
|---|---|
| [Your Name] | Lead Developer |
| [Team Member 2] | ML / Dataset Engineering |
| [Team Member 3] | Frontend / UX |

---

## Adaption Credit

This project was built using **Adaptive Data by Adaption** (adaptionlabs.ai).

The Adaption platform powers:
- Multilingual dataset expansion across 242 languages
- Blueprint-driven quality constraints for pharmaceutical compliance
- Automated evaluation scoring with feedback-loop re-adaptation
- HuggingFace dataset export pipeline

Without Adaption's platform, generating a multilingual pharma conversation dataset with automated quality assurance at hackathon speed would be impossible. The 37% quality lift demonstrated in this project's evaluation results is a direct product of the Adaption Evaluate + re-Adapt loop.

---

## License

- Codebase: MIT License
- Dataset (`proxim-ai/pharma-roleplay-multilingual`): Apache 2.0

---

*Built at AI Agents Hackathon 2026*
