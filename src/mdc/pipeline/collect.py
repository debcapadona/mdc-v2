"""
Collection Pipeline — Orchestrates all collectors and stores results.

Usage:
    mdc collect                    # Run all collectors
    mdc collect --source bluesky   # Run one collector
    mdc collect --dry-run          # Show what would be collected
"""

import json
import logging
from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import insert as pg_insert

from mdc.collectors.base import BaseCollector, CollectedPost
from mdc.collectors.bluesky import BlueskyCollector
from mdc.collectors.hackernews import HackerNewsCollector
from mdc.collectors.reddit import PullPushCollector, RedditCollector
from mdc.collectors.youtube import YouTubeCollector
from mdc.db.models import Post, Source
from mdc.db.session import get_db_session

logger = logging.getLogger(__name__)

# Registry of all available collectors
COLLECTOR_REGISTRY: dict[str, type[BaseCollector]] = {
    "bluesky": BlueskyCollector,
    "youtube": YouTubeCollector,
    "reddit": RedditCollector,
    "pullpush": PullPushCollector,
    "hackernews": HackerNewsCollector,
}


def get_collector(name: str, **kwargs) -> BaseCollector:
    """Instantiate a collector by name."""
    if name not in COLLECTOR_REGISTRY:
        raise ValueError(
            f"Unknown collector: {name}. Available: {list(COLLECTOR_REGISTRY.keys())}"
        )
    return COLLECTOR_REGISTRY[name](**kwargs)


def run_collection(
    sources: list[str] | None = None,
    limit: int | None = None,
    dry_run: bool = False,
) -> dict:
    """
    Run collection from specified sources (or all).

    Returns:
        Dict with collection stats per source.
    """
    targets = sources or ["bluesky", "youtube", "hackernews"]
    stats = {}

    for source_name in targets:
        logger.info(f"{'[DRY RUN] ' if dry_run else ''}Starting: {source_name}")

        try:
            collector = get_collector(source_name)

            # Validate config
            errors = collector.validate_config()
            if errors:
                logger.warning(f"Skipping {source_name}: {', '.join(errors)}")
                stats[source_name] = {"status": "skipped", "errors": errors}
                continue

            if dry_run:
                stats[source_name] = {
                    "status": "dry_run",
                    "display_name": collector.display_name,
                    "demographic": collector.demographic_profile,
                }
                continue

            # Collect
            posts = collector.collect(limit=limit)

            # Store
            stored = store_posts(posts)

            stats[source_name] = {
                "status": "success",
                "collected": len(posts),
                "stored": stored,
                "display_name": collector.display_name,
            }
            logger.info(
                f"  {source_name}: collected={len(posts)}, stored={stored}"
            )

        except Exception as e:
            logger.error(f"Collection failed for {source_name}: {e}")
            stats[source_name] = {"status": "error", "error": str(e)}

    return stats


def store_posts(posts: list[CollectedPost]) -> int:
    """
    Store collected posts in the database.
    Uses upsert (INSERT ... ON CONFLICT DO NOTHING) for idempotency.
    Returns number of new posts stored.
    """
    if not posts:
        return 0

    stored = 0

    with get_db_session() as db:
        # Ensure source records exist
        source_types = {p.source_type for p in posts}
        for st in source_types:
            existing = db.query(Source).filter_by(name=st).first()
            if not existing:
                db.add(Source(name=st, source_type=st))
        db.flush()

        # Get source ID mapping
        source_map = {
            s.name: s.id for s in db.query(Source).all()
        }

        # Batch insert posts
        for post in posts:
            source_id = source_map.get(post.source_type)
            if not source_id:
                continue

            # Check if post already exists
            existing = db.query(Post).filter_by(id=post.source_id).first()
            if existing:
                continue

            db.add(
                Post(
                    id=post.source_id,
                    source_id=source_id,
                    subreddit=post.subreddit,
                    title=post.title,
                    body=post.body,
                    author=post.author,
                    score=post.score,
                    num_comments=post.num_comments,
                    created_at=post.created_at,
                    collected_at=datetime.now(timezone.utc),
                    parent_id=post.parent_id,
                    demographic_tags=json.dumps(post.demographic_tags) if post.demographic_tags else None,
                    word_count=len(post.body.split()) if post.body else 0,
                )
            )
            stored += 1

            # Batch flush every 500
            if stored % 500 == 0:
                db.flush()

    return stored
