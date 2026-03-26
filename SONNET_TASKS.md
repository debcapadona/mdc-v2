# MDC v2 — Sonnet Task List

## Context
You are continuing work on MDC (Market Dynamics Classifier), a predictive
linguistics system that detects collective intuition signals by measuring
linguistic drift across social media. Opus built the foundation — your job
is to wire up the working pieces and fill in the gaps.

The codebase is in `/mdc-v2/`. Run `python -m pytest tests/ -v` frequently
to make sure nothing is broken. There are currently 25 passing tests.

---

## Phase 1: Get Data Flowing (Priority: NOW)

### Task 1.1: Live-test Bluesky collector
- Run `mdc collect --source bluesky --limit 100`
- Verify posts are collected and stored in Postgres
- If there are any bugs in the websocket connection or DB storage, fix them
- The Bluesky collector needs NO API keys — it should just work

### Task 1.2: Live-test HN collector
- Run `mdc collect --source hackernews --limit 200`
- Verify stories + comments are stored in Postgres
- HN collector also needs NO API keys

### Task 1.3: Fix any DB storage issues
- The `store_posts()` function in `src/mdc/pipeline/collect.py` does the
  actual DB writes. It may need debugging since it hasn't been tested against
  a live Postgres instance yet.
- Make sure upserts work (running collect twice shouldn't create duplicates)

### Task 1.4: Wire up the classify pipeline
- The `classify` CLI command in `cli.py` is stubbed out
- Create `src/mdc/pipeline/classify.py` that:
  1. Queries unclassified posts from DB (posts without a PostClassification)
  2. Sends them through `GroqClassifier.classify()` in batches
  3. Stores the results in PostClassification + DimensionScore tables
  4. Shows progress (use rich console)
- Wire this into the `mdc classify` CLI command
- Add `--limit` and `--dry-run` options
- REQUIRES: GROQ_API_KEY in .env

### Task 1.5: Test the full pipeline end-to-end
- Collect ~50 posts from Bluesky or HN
- Classify them via Groq
- Verify scores are stored in dimension_scores table
- Print a sample of results to verify they make sense

---

## Phase 2: Data Quality + YouTube (Priority: HIGH)

### Task 2.1: YouTube collector setup
- Get a YouTube API key from Google Cloud Console
- Add to .env as YOUTUBE_API_KEY
- Run `mdc collect --source youtube --limit 100`
- Verify demographic-tagged comments are stored
- The channel lists are in `src/mdc/collectors/youtube.py` DEMOGRAPHIC_CHANNELS

### Task 2.2: Add PullPush as Reddit fallback
- Since Reddit API approval is tricky, make PullPush the default Reddit source
- Run `mdc collect --source pullpush --limit 200`
- Verify it works

### Task 2.3: Add demographic metadata to DB
- The CollectedPost has `demographic_tags` but the Post DB model doesn't
  store them yet
- Add a `demographic_tags` column to the Post model (TEXT, store as JSON string)
- Update `store_posts()` in pipeline/collect.py to save tags
- This is important for later analysis — slicing drift by demographic

### Task 2.4: Add basic data quality checks
- In pipeline/collect.py, add filtering:
  - Skip posts that are mostly URLs
  - Skip posts under 5 words (already in CollectedPost.has_meaningful_text)
  - Skip posts that look like bots (repeated text, etc.)
  - Log how many posts were filtered and why

---

## Phase 3: Classification Pipeline Robustness (Priority: MEDIUM)

### Task 3.1: Batch classification with progress
- The Groq classifier has `classify_batch()` but it's sequential
- Add a progress bar using rich
- Add cost tracking (log estimated $ spent per batch)
- Add resume capability — if a run fails halfway, it should pick up where
  it left off (query for unclassified posts)

### Task 3.2: Keyword validation integration
- CertaintyCollapse has a `keyword_validate()` method
- After Groq classifies a post, run keyword validation on dimensions that have it
- Log discrepancies but don't override Groq scores
- Store validation results in DimensionScore.metadata_json

### Task 3.3: Classification summary report
- After a classify run, print a summary:
  - Number of posts classified
  - Average score per dimension
  - Score distribution (how many posts scored > 0.5, < -0.5, etc.)
  - Estimated Groq cost
  - Any keyword validation flags

---

## Phase 4: Query + API Layer (Priority: MEDIUM)

### Task 4.1: Add query functions
- Create `src/mdc/pipeline/query.py` with functions:
  - `get_dimension_timeseries(dimension_name, start_date, end_date, source=None)`
    → returns daily average scores
  - `get_posts_by_score(dimension_name, min_score, max_score, limit)`
    → returns posts with extreme scores
  - `get_collection_stats()` → total posts by source, date range, etc.

### Task 4.2: Wire up FastAPI endpoints
- In `src/mdc/api/app.py`, add:
  - `GET /api/timeseries/{dimension}?start=&end=&source=`
  - `GET /api/posts/{dimension}?min_score=&max_score=&limit=`
  - `GET /api/stats`
- Use the query functions from 4.1
- Return JSON responses

### Task 4.3: Add the /api/dimensions endpoint with scores
- Extend the existing `/dimensions` endpoint to include
  score stats if data exists (min, max, mean, count)

---

## Phase 5: Operational (Priority: LOWER)

### Task 5.1: Alembic migrations
- Set up Alembic properly with `alembic init`
- Generate initial migration from current models
- This replaces the `mdc db init` approach with proper migrations

### Task 5.2: Logging setup
- Create a proper logging config (not just basicConfig)
- Log to file + console
- Include timestamps, log levels
- Collector logs should show collection stats

### Task 5.3: Add more tests
- Test store_posts() with mock DB
- Test classify pipeline with mock Groq responses
- Test query functions
- Target: 40+ tests

---

## Rules for Sonnet

1. **Run tests after every change**: `python -m pytest tests/ -v`
2. **Don't change the dimension prompts** — those were carefully tuned by Opus
3. **Don't restructure the project** — the architecture is set
4. **Do fix bugs** — if something doesn't work when you test it live, fix it
5. **Do add tests** — every new function should have at least one test
6. **Ask Deb if unsure** — especially about API keys, budget, or design decisions
7. **Keep the CLI working** — `mdc <command>` should always work
8. **Commit messages should be clear** — "Fix Bluesky websocket timeout handling"

## Files You'll Touch Most
- `src/mdc/pipeline/collect.py` — collection orchestration
- `src/mdc/pipeline/classify.py` — NEW: classification pipeline
- `src/mdc/pipeline/query.py` — NEW: data query functions
- `src/mdc/cli.py` — CLI commands
- `src/mdc/api/app.py` — FastAPI endpoints
- `src/mdc/db/models.py` — if adding demographic_tags column
- `tests/` — new tests for everything above

## Files You Should NOT Touch
- `src/mdc/dimensions/registry.py` — tuned by Opus, leave it
- `src/mdc/classifiers/groq_classifier.py` — working, tested
- `src/mdc/discovery/drift_detector.py` — not needed yet
- `src/mdc/config.py` — unless adding new env vars
