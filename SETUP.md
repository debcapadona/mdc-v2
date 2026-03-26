# MDC v2 — Setup Instructions

## Prerequisites
- Python 3.11+ installed
- Docker + Docker Compose installed (for Postgres)
- Git installed

## Step 1: Unpack and Install

```bash
# Unpack the tarball
tar xzf mdc-v2.tar.gz
cd mdc-v2

# Create a virtual environment
python -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate

# Install in dev mode
pip install -e ".[dev]"
```

## Step 2: Environment Config

```bash
# Copy the example env file
cp .env.example .env

# Edit .env and fill in your API keys:
#   GROQ_API_KEY=your-groq-key        (from console.groq.com)
#   YOUTUBE_API_KEY=your-yt-key        (from console.cloud.google.com)
#   REDDIT_CLIENT_ID=your-id           (optional — if you have one)
#   REDDIT_CLIENT_SECRET=your-secret   (optional — if you have one)
```

### Getting API Keys

**Groq (required for classification):**
1. Go to https://console.groq.com
2. Sign up / log in
3. Create an API key
4. Add to .env as GROQ_API_KEY

**YouTube (required for YouTube collector):**
1. Go to https://console.cloud.google.com
2. Create a new project (or use existing)
3. Enable "YouTube Data API v3"
4. Go to Credentials → Create Credentials → API Key
5. Add to .env as YOUTUBE_API_KEY

**Reddit (optional — PullPush is the fallback):**
1. Go to https://www.reddit.com/prefs/apps
2. Create a "script" type application
3. Note the client ID (under the app name) and secret
4. Add to .env as REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET

## Step 3: Start Postgres

```bash
# Start just the database
docker compose up db -d

# Verify it's running
docker compose ps
```

## Step 4: Initialize the Database

```bash
# Create tables and seed dimensions
mdc db init
```

You should see all 14 dimensions get created.

## Step 5: Test the Collectors (No API Keys Needed!)

These two collectors work with ZERO configuration:

```bash
# Test Bluesky — connects to Jetstream, grabs live posts
# Ctrl+C to stop early (or wait for the sample window)
mdc collect --source bluesky --limit 50

# Test Hacker News — pulls top stories + comments
mdc collect --source hackernews --limit 100
```

## Step 6: Run Tests

```bash
# Run the full test suite
python -m pytest tests/ -v
```

All 25 tests should pass.

## Step 7: Verify What You Have

```bash
# List all registered dimensions
mdc dimensions

# Check available collectors
mdc collect --dry-run

# Estimate Groq classification costs
mdc cost-estimate --posts 10000
```

## Project Structure

```
mdc-v2/
├── pyproject.toml              # Package config + dependencies
├── docker-compose.yml          # Postgres + app containers
├── Dockerfile
├── .env                        # Your API keys (gitignored)
├── .env.example                # Template
├── PROJECT_SPEC.md             # Architecture doc
├── src/mdc/
│   ├── config.py               # All settings from .env
│   ├── cli.py                  # CLI commands (mdc collect, etc.)
│   ├── db/
│   │   ├── models.py           # SQLAlchemy models (Post, Dimension, etc.)
│   │   └── session.py          # DB connection management
│   ├── collectors/
│   │   ├── base.py             # BaseCollector interface + CollectedPost
│   │   ├── bluesky.py          # Bluesky Jetstream (FREE, no auth)
│   │   ├── youtube.py          # YouTube comments (FREE, needs API key)
│   │   ├── reddit.py           # Reddit + PullPush fallback
│   │   └── hackernews.py       # HN Firebase API (FREE, no auth)
│   ├── dimensions/
│   │   └── registry.py         # 14 MDC dimensions with Groq prompts
│   ├── classifiers/
│   │   └── groq_classifier.py  # Groq LLM classification
│   ├── discovery/
│   │   └── drift_detector.py   # Bi-weekly drift detection
│   ├── pipeline/
│   │   └── collect.py          # Collection orchestrator
│   └── api/
│       └── app.py              # FastAPI (stub)
└── tests/                      # 25 tests passing
```

## CLI Commands

```bash
mdc collect                      # Collect from all sources
mdc collect --source bluesky     # Collect from one source
mdc collect --source bluesky --limit 50   # Limit posts
mdc collect --dry-run            # Show what would run
mdc classify --dry-run           # Estimate Groq costs
mdc dimensions                   # List all 14 dimensions
mdc cost-estimate --posts 10000  # Cost calculator
mdc db init                      # Create/seed database
mdc serve                        # Start FastAPI server
```

## What's Working Now
- ✅ All 4 collectors (Bluesky + HN work with zero config)
- ✅ 14 MDC dimensions with rich Groq prompts
- ✅ Groq classifier (needs GROQ_API_KEY)
- ✅ Database models + storage pipeline
- ✅ CLI with all commands
- ✅ 25 passing tests

## What's Next (Sonnet Task List)
See SONNET_TASKS.md for the prioritized task list.
