# MDC v2 — Market Dynamics Classifier
## Collective Intuition Detection Through Linguistic Drift

### Core Thesis
People unconsciously detect patterns before they can articulate them. That detection
leaks into language — word choice, tense, certainty, emotional weight. By measuring
linguistic shifts across thousands of people over time, we can see what the crowd
senses is coming before it becomes news.

This is not prediction. This is **perception aggregation** — early signal detection
from linguistic drift.

### Architecture Overview

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐     ┌──────────────┐
│  Collectors  │────▶│   Database   │────▶│  Analyzers   │────▶│  Frontend    │
│  (daily)     │     │  (Postgres)  │     │  (batch)     │     │  (FastAPI)   │
└─────────────┘     └──────────────┘     └─────────────┘     └──────────────┘
                                               │
                                    ┌──────────┴──────────┐
                                    │                     │
                              ┌─────▼─────┐        ┌─────▼──────┐
                              │   Groq    │        │   BERT     │
                              │ (R&D/cal) │        │ (prod)     │
                              └───────────┘        └────────────┘
```

### Budget Model
- **R&D Budget:** $200 (Groq credits) — build, train, calibrate drift frequency
- **Operating Budget:** Separate, minimize aggressively
  - Target: <$20/mo steady-state
  - Groq for initial classification + bi-weekly discovery
  - BERT distillation for zero-cost production inference
  - Periodic Groq discovery runs (pennies) for drift detection

### Data Pipeline

**Collection (daily/weekly):**
- Reddit via API (free tier)
- Future: HN, Mastodon, others
- Store raw posts + metadata in Postgres

**Analysis (batch):**
- Phase 1: Groq classifies all dimensions (R&D phase)
- Phase 2: BERT handles classification (production phase)
- Keyword analyzers retained as validation/sanity checks

**Discovery (bi-weekly):**
- Groq open-ended analysis on fresh sample (~1K posts)
- "What patterns exist that don't fit existing dimensions?"
- Log findings, track per-dimension drift rates
- After 3-4 months: calculate optimal retraining frequency per dimension

### MDC Dimensions (v1 → v2)

Pluggable dimension registry. Start with 7, grow organically.

| # | Dimension            | What it detects                                    |
|---|---------------------|----------------------------------------------------|
| 1 | Certainty Collapse  | "if/maybe" → "when/will" = crowd decided it's real |
| 2 | Pronoun Flip        | "they" → "we" = people feel personally affected     |
| 3 | Emotional Valence   | Sentiment tone shift                                |
| 4 | Temporal Bleed      | Past tense for future events = foregone conclusion  |
| 5 | Time Compression    | "accelerating/can't keep up" = timeline shortening  |
| 6 | Sacred/Profane      | Religious language in secular spaces = existential  |
| 7 | Temporal Proximity  | Urgency markers = how imminent it feels             |
| ? | TBD via discovery   | New dimensions emerge from bi-weekly Groq runs      |

### Tech Stack
- **Language:** Python 3.11+
- **Database:** PostgreSQL (single DB, Alembic migrations)
- **Config:** Pydantic Settings + .env
- **LLM (R&D):** Groq (Llama 3.1)
- **LLM (prod):** Fine-tuned BERT / small transformers
- **API:** FastAPI
- **Frontend:** TBD (React/HTMX/static)
- **Infrastructure:** Docker Compose
- **CI:** GitHub Actions (future)

### Project Structure
```
mdc-v2/
├── pyproject.toml
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── alembic/                    # DB migrations
├── src/
│   └── mdc/
│       ├── __init__.py
│       ├── config.py           # Pydantic settings
│       ├── db/
│       │   ├── models.py       # SQLAlchemy models
│       │   ├── session.py      # Connection management
│       │   └── migrations/
│       ├── collectors/
│       │   ├── base.py         # Collector interface
│       │   ├── reddit.py
│       │   └── hackernews.py
│       ├── dimensions/
│       │   ├── registry.py     # Pluggable dimension system
│       │   ├── base.py         # Dimension interface
│       │   ├── certainty.py
│       │   ├── pronoun.py
│       │   ├── valence.py
│       │   ├── temporal_bleed.py
│       │   ├── time_compression.py
│       │   ├── sacred_profane.py
│       │   └── temporal_proximity.py
│       ├── classifiers/
│       │   ├── groq_classifier.py   # Teacher (R&D)
│       │   ├── bert_classifier.py   # Student (prod)
│       │   └── keyword_validator.py # Sanity check
│       ├── discovery/
│       │   ├── drift_detector.py    # Bi-weekly Groq discovery
│       │   └── drift_log.py         # Track what's changing
│       ├── pipeline/
│       │   ├── collect.py      # Daily collection job
│       │   ├── classify.py     # Batch classification
│       │   ├── discover.py     # Bi-weekly discovery
│       │   └── train.py        # BERT training pipeline
│       ├── api/
│       │   ├── app.py          # FastAPI app
│       │   ├── routes/
│       │   └── schemas.py
│       └── cli.py              # Click CLI entry point
├── tests/
│   ├── test_dimensions/
│   ├── test_collectors/
│   ├── test_classifiers/
│   └── test_pipeline/
└── data/                       # Local data (gitignored)
    └── .gitkeep
```

### Phase Plan
1. **Foundation:** Project skeleton, DB, config, Docker
2. **Collection:** Reddit collector, daily batch job
3. **Classification:** Groq classifier for all 7 dimensions
4. **Storage:** Score storage, time-series queries
5. **Discovery:** Bi-weekly drift detection
6. **Distillation:** BERT training from Groq labels
7. **Frontend:** Dashboard for exploring signals
8. **Calibration:** Determine retraining frequency from drift data
