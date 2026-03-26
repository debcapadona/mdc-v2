"""
Query Pipeline — Reusable data access functions for API and CLI.

All analysis queries live here. Keeps the API layer thin.
"""

import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, text

from mdc.db.models import Dimension, DimensionScore, Post, PostClassification, Source
from mdc.db.session import get_db_session

logger = logging.getLogger(__name__)


# ── Time Series ────────────────────────────────────────────────────────────────

def get_dimension_timeseries(
    dimension_name: str,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    source: Optional[str] = None,
    granularity: str = "day",  # "day" or "week"
) -> list[dict]:
    """
    Daily (or weekly) average scores for a dimension over a date range.

    Returns:
        List of {"date": "2025-01-15", "avg_score": 0.23, "count": 412, "source": "bluesky"}
    """
    if not end_date:
        end_date = datetime.now(timezone.utc)
    if not start_date:
        start_date = end_date - timedelta(days=90)

    with get_db_session() as db:
        dim = db.query(Dimension).filter_by(name=dimension_name).first()
        if not dim:
            return []

        # Base query: join post → classification → score → (optionally) source
        query = (
            db.query(
                func.date_trunc(granularity, Post.created_at).label("bucket"),
                func.avg(DimensionScore.score).label("avg_score"),
                func.count(DimensionScore.id).label("count"),
                func.min(DimensionScore.score).label("min_score"),
                func.max(DimensionScore.score).label("max_score"),
                func.stddev(DimensionScore.score).label("stddev"),
            )
            .join(PostClassification, Post.id == PostClassification.post_id)
            .join(DimensionScore, PostClassification.id == DimensionScore.classification_id)
            .filter(DimensionScore.dimension_id == dim.id)
            .filter(Post.created_at >= start_date)
            .filter(Post.created_at <= end_date)
        )

        if source:
            query = query.join(Source, Post.source_id == Source.id).filter(
                Source.name == source
            )

        rows = query.group_by("bucket").order_by("bucket").all()

        return [
            {
                "date": row.bucket.date().isoformat() if row.bucket else None,
                "avg_score": round(float(row.avg_score), 4) if row.avg_score else None,
                "count": row.count,
                "min_score": round(float(row.min_score), 4) if row.min_score else None,
                "max_score": round(float(row.max_score), 4) if row.max_score else None,
                "stddev": round(float(row.stddev), 4) if row.stddev else None,
                "source": source,
            }
            for row in rows
        ]


# ── Extreme Posts ──────────────────────────────────────────────────────────────

def get_posts_by_score(
    dimension_name: str,
    min_score: float = 0.5,
    max_score: float = 1.0,
    limit: int = 20,
    source: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> list[dict]:
    """
    Posts with dimension scores in a given range. Useful for finding
    examples of extreme language — the stuff that's actually interesting.

    Returns:
        List of post dicts with text, scores, metadata.
    """
    with get_db_session() as db:
        dim = db.query(Dimension).filter_by(name=dimension_name).first()
        if not dim:
            return []

        query = (
            db.query(Post, DimensionScore)
            .join(PostClassification, Post.id == PostClassification.post_id)
            .join(DimensionScore, PostClassification.id == DimensionScore.classification_id)
            .filter(DimensionScore.dimension_id == dim.id)
            .filter(DimensionScore.score >= min_score)
            .filter(DimensionScore.score <= max_score)
            .order_by(DimensionScore.score.desc())
        )

        if source:
            query = query.join(Source, Post.source_id == Source.id).filter(
                Source.name == source
            )
        if start_date:
            query = query.filter(Post.created_at >= start_date)
        if end_date:
            query = query.filter(Post.created_at <= end_date)

        rows = query.limit(limit).all()

        return [
            {
                "post_id": post.id,
                "body": post.body[:500] if post.body else "",
                "title": post.title,
                "author": post.author,
                "created_at": post.created_at.isoformat() if post.created_at else None,
                "subreddit": post.subreddit,
                "url": None,  # We'll add this if we store URLs later
                "score": round(float(score.score), 4),
                "metadata": json.loads(score.metadata_json) if score.metadata_json else None,
                "demographic_tags": json.loads(post.demographic_tags) if post.demographic_tags else [],
            }
            for post, score in rows
        ]


# ── Collection Stats ───────────────────────────────────────────────────────────

def get_collection_stats() -> dict:
    """
    High-level stats on what we've collected.

    Returns:
        Dict with totals by source, date range, classification status.
    """
    with get_db_session() as db:
        # Posts by source
        by_source = (
            db.query(Source.name, func.count(Post.id).label("count"))
            .join(Post, Source.id == Post.source_id)
            .group_by(Source.name)
            .all()
        )

        # Date range
        date_range = db.query(
            func.min(Post.created_at).label("earliest"),
            func.max(Post.created_at).label("latest"),
        ).first()

        # Classification coverage
        total_posts = db.query(func.count(Post.id)).scalar() or 0
        classified_posts = db.query(func.count(PostClassification.id)).scalar() or 0

        # Dimension score counts
        dim_counts = (
            db.query(Dimension.display_name, func.count(DimensionScore.id).label("count"))
            .join(DimensionScore, Dimension.id == DimensionScore.dimension_id)
            .group_by(Dimension.id, Dimension.display_name)
            .all()
        )

        return {
            "total_posts": total_posts,
            "classified_posts": classified_posts,
            "unclassified_posts": total_posts - classified_posts,
            "classification_coverage_pct": round(
                (classified_posts / total_posts * 100) if total_posts > 0 else 0, 1
            ),
            "by_source": {row.name: row.count for row in by_source},
            "date_range": {
                "earliest": date_range.earliest.isoformat() if date_range and date_range.earliest else None,
                "latest": date_range.latest.isoformat() if date_range and date_range.latest else None,
            },
            "dimension_score_counts": {row.display_name: row.count for row in dim_counts},
        }


def get_dimension_stats() -> list[dict]:
    """
    Per-dimension statistics — averages, distributions, count.
    Good for the dashboard dimensions overview.
    """
    with get_db_session() as db:
        rows = (
            db.query(
                Dimension.name,
                Dimension.display_name,
                Dimension.description,
                Dimension.score_min,
                Dimension.score_max,
                func.count(DimensionScore.id).label("score_count"),
                func.avg(DimensionScore.score).label("avg_score"),
                func.min(DimensionScore.score).label("min_score"),
                func.max(DimensionScore.score).label("max_score"),
                func.stddev(DimensionScore.score).label("stddev"),
            )
            .outerjoin(DimensionScore, Dimension.id == DimensionScore.dimension_id)
            .filter(Dimension.active.is_(True))
            .group_by(
                Dimension.id,
                Dimension.name,
                Dimension.display_name,
                Dimension.description,
                Dimension.score_min,
                Dimension.score_max,
            )
            .order_by(Dimension.name)
            .all()
        )

        return [
            {
                "name": row.name,
                "display_name": row.display_name,
                "description": row.description,
                "score_range": [row.score_min, row.score_max],
                "stats": {
                    "count": row.score_count or 0,
                    "avg": round(float(row.avg_score), 4) if row.avg_score else None,
                    "min": round(float(row.min_score), 4) if row.min_score else None,
                    "max": round(float(row.max_score), 4) if row.max_score else None,
                    "stddev": round(float(row.stddev), 4) if row.stddev else None,
                },
            }
            for row in rows
        ]
