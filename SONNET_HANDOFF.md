# MDC v2 — Sonnet Handoff Prompt

Copy everything below this line and paste it as your first message to Sonnet:

---

I'm building MDC (Market Dynamics Classifier) — a predictive linguistics system that detects collective intuition by measuring linguistic drift across social media posts. Think of it as a "Webbot" for detecting what crowds unconsciously sense is coming, based on how their language changes.

Opus built the v2 foundation. Your job is to wire up the pieces and get data flowing. Here's where we are:

## What exists (all working, 25 tests passing):

**Project location:** I'll upload mdc-v2.tar.gz — unpack it and work from there.

**Architecture:**
- Python package at `src/mdc/` with pyproject.toml (installable via `pip install -e ".[dev]"`)
- Postgres database via Docker Compose
- Pydantic settings from .env file
- CLI via Click (`mdc <command>`)

**Components built:**
- **14 MDC dimensions** with rich Groq classification prompts (registry.py) — DO NOT MODIFY THESE
- **4 data collectors**: Bluesky Jetstream (free, no auth), YouTube comments (free, needs API key), Reddit (needs OAuth), HN (free, no auth), plus PullPush as Reddit fallback
- **Groq classifier** that sends posts through all 14 dimensions in one API call
- **DB models**: Post, Source, Dimension, PostClassification, DimensionScore, DriftLog, TrainingRun
- **Collection pipeline** that orchestrates collectors and stores to Postgres
- **Drift detector** (for later — bi-weekly Groq discovery runs)
- **FastAPI stub**
- **CLI**: `mdc collect`, `mdc classify`, `mdc dimensions`, `mdc db init`, etc.

**What needs to happen (in priority order):**

1. **Get data flowing**: Live-test Bluesky and HN collectors (zero config needed), fix any DB storage bugs
2. **Wire up classification**: Build `src/mdc/pipeline/classify.py` that queries unclassified posts, sends through Groq, stores scores
3. **Test end-to-end**: Collect → Classify → Verify scores make sense
4. **YouTube collector**: Set up API key, test demographic-tagged collection
5. **Add demographic_tags** to DB model (it's on CollectedPost but not stored yet)
6. **Query layer**: Time-series queries, extreme score lookups, stats
7. **FastAPI endpoints**: Wire queries to API routes

**Read these files first:**
- `SETUP.md` — full setup instructions
- `SONNET_TASKS.md` — detailed task list with specific instructions
- `PROJECT_SPEC.md` — architecture overview

**Rules:**
- Run `python -m pytest tests/ -v` after every change
- Don't modify `src/mdc/dimensions/registry.py` — those prompts were carefully tuned
- Don't restructure the project — the architecture is set by Opus
- Do fix bugs, do add tests, do improve error handling
- Ask me if unsure about API keys, budget, or design decisions

**My setup:** I have Docker installed, Python 3.11+, and these API keys available:
- GROQ_API_KEY (for classification)
- YOUTUBE_API_KEY (for YouTube comments)
- Reddit API was rejected 3x, so use PullPush as fallback

Start with Task 1.1 from SONNET_TASKS.md — live-test the Bluesky collector.
