"""
MDC Database Models

Single Postgres database. All tables defined here.
Alembic handles migrations.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Source(Base):
    """Data source (reddit, hackernews, mastodon, etc.)"""

    __tablename__ = "sources"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    source_type = Column(String(50), nullable=False)  # reddit, hackernews, mastodon
    created_at = Column(DateTime, default=datetime.utcnow)

    posts = relationship("Post", back_populates="source")


class Post(Base):
    """A single collected post/comment from any source."""

    __tablename__ = "posts"

    id = Column(String(255), primary_key=True)  # Source-specific ID (e.g., reddit post ID)
    source_id = Column(Integer, ForeignKey("sources.id"), nullable=False)
    subreddit = Column(String(100))  # Nullable — not all sources have subreddits
    title = Column(Text)
    body = Column(Text)
    author = Column(String(255))
    score = Column(Integer)
    num_comments = Column(Integer)
    created_at = Column(DateTime, nullable=False)
    collected_at = Column(DateTime, default=datetime.utcnow)
    parent_id = Column(String(255))  # For comments/replies
    demographic_tags = Column(Text)  # JSON string, e.g. '["18-35", "tech"]'
    word_count = Column(Integer)  # Stored at collection time

    source = relationship("Source", back_populates="posts")
    classification = relationship("PostClassification", back_populates="post", uselist=False)

    __table_args__ = (
        Index("idx_posts_created_at", "created_at"),
        Index("idx_posts_source_id", "source_id"),
        Index("idx_posts_subreddit", "subreddit"),
    )


class Dimension(Base):
    """Registry of MDC dimensions. Pluggable — add new ones without schema changes."""

    __tablename__ = "dimensions"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)  # e.g., "certainty_collapse"
    display_name = Column(String(200), nullable=False)  # e.g., "Certainty Collapse"
    description = Column(Text)
    version = Column(Integer, default=1)  # Increment on retrain/recalibrate
    score_min = Column(Float, default=-1.0)
    score_max = Column(Float, default=1.0)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PostClassification(Base):
    """Classification results for a post. One row per post, scores stored as JSON-like columns."""

    __tablename__ = "post_classifications"

    id = Column(Integer, primary_key=True)
    post_id = Column(String(255), ForeignKey("posts.id"), unique=True, nullable=False)
    classifier = Column(String(50), nullable=False)  # "groq", "bert", "keyword"
    classifier_version = Column(String(50))  # Model version / prompt hash
    classified_at = Column(DateTime, default=datetime.utcnow)

    post = relationship("Post", back_populates="classification")
    scores = relationship("DimensionScore", back_populates="classification")

    __table_args__ = (Index("idx_classifications_post", "post_id"),)


class DimensionScore(Base):
    """Individual dimension score for a classification. One row per dimension per post."""

    __tablename__ = "dimension_scores"

    id = Column(Integer, primary_key=True)
    classification_id = Column(
        Integer, ForeignKey("post_classifications.id"), nullable=False
    )
    dimension_id = Column(Integer, ForeignKey("dimensions.id"), nullable=False)
    score = Column(Float, nullable=False)
    confidence = Column(Float)  # Optional — how confident the classifier was
    metadata_json = Column(Text)  # Optional — extra detail (detected phrases, etc.)

    classification = relationship("PostClassification", back_populates="scores")
    dimension = relationship("Dimension")

    __table_args__ = (
        UniqueConstraint("classification_id", "dimension_id", name="uq_class_dim"),
        Index("idx_scores_dimension", "dimension_id"),
        Index("idx_scores_classification", "classification_id"),
    )


class DriftLog(Base):
    """Log of bi-weekly discovery runs. Tracks what Groq found that's new."""

    __tablename__ = "drift_logs"

    id = Column(Integer, primary_key=True)
    run_date = Column(DateTime, nullable=False)
    sample_size = Column(Integer, nullable=False)
    sample_start_date = Column(DateTime)
    sample_end_date = Column(DateTime)
    findings_json = Column(Text)  # What Groq discovered
    new_patterns = Column(Text)  # Patterns not in existing dimensions
    dimension_drift_json = Column(Text)  # Per-dimension distribution shift
    groq_cost_estimate = Column(Float)  # Track spend
    created_at = Column(DateTime, default=datetime.utcnow)


class TrainingRun(Base):
    """Record of BERT training runs for audit trail."""

    __tablename__ = "training_runs"

    id = Column(Integer, primary_key=True)
    dimension_id = Column(Integer, ForeignKey("dimensions.id"), nullable=False)
    training_samples = Column(Integer)
    val_loss = Column(Float)
    correlation = Column(Float)
    model_path = Column(String(500))
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    notes = Column(Text)

    dimension = relationship("Dimension")
