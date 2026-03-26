"""
Base Collector — Interface for all data sources.

Every collector must:
1. Know its source name and demographic profile
2. Implement a collect() method that returns standardized posts
3. Handle its own rate limiting and error recovery
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class CollectedPost:
    """Standardized post format across all sources."""

    source_id: str  # Unique ID from the source (e.g., reddit post ID, bsky rkey)
    source_type: str  # "bluesky", "youtube", "reddit", "hackernews"
    body: str  # The actual text content
    created_at: datetime

    # Optional fields — not all sources have these
    title: str | None = None
    author: str | None = None
    score: int | None = None
    num_comments: int | None = None
    parent_id: str | None = None  # For replies/comments
    subreddit: str | None = None  # Reddit-specific
    channel_id: str | None = None  # YouTube-specific
    video_id: str | None = None  # YouTube-specific
    url: str | None = None

    # Demographic metadata — set by collector
    demographic_tags: list[str] = field(default_factory=list)  # e.g., ["gen_z", "tech"]
    language: str | None = None  # ISO 639-1 code

    def has_meaningful_text(self, min_words: int = 5) -> bool:
        """Check if post has enough text to be worth classifying."""
        if not self.body:
            return False
        words = self.body.strip().split()
        return len(words) >= min_words


class BaseCollector(ABC):
    """Base class for all data source collectors."""

    @property
    @abstractmethod
    def source_type(self) -> str:
        """Machine name: 'bluesky', 'youtube', 'reddit', 'hackernews'"""
        ...

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human name: 'Bluesky Jetstream', 'YouTube Comments', etc."""
        ...

    @property
    def demographic_profile(self) -> str:
        """Description of who this source represents."""
        return "general"

    @abstractmethod
    def collect(self, limit: int | None = None) -> list[CollectedPost]:
        """
        Collect posts from this source.

        Args:
            limit: Max posts to collect (None = use source default).

        Returns:
            List of CollectedPost objects.
        """
        ...

    def validate_config(self) -> list[str]:
        """
        Check if this collector has everything it needs to run.
        Returns list of error messages (empty = good to go).
        """
        return []
