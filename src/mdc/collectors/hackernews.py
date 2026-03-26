"""
Hacker News Collector — Free, no auth, clean tech/finance signal.

Uses the official HN Firebase API (no rate limits, no auth).
https://github.com/HackerNews/API

Small volume but high quality. Good signal for tech industry
sentiment and early-stage trend detection.
"""

import logging
import time
from datetime import datetime, timezone

import httpx

from mdc.collectors.base import BaseCollector, CollectedPost

logger = logging.getLogger(__name__)

HN_API = "https://hacker-news.firebaseio.com/v0"


class HackerNewsCollector(BaseCollector):
    """Collect stories and comments from Hacker News."""

    source_type = "hackernews"
    display_name = "Hacker News"
    demographic_profile = "25-50, tech/finance professionals, analytical"

    def __init__(
        self,
        max_stories: int = 100,
        comments_per_story: int = 30,
        story_types: list[str] | None = None,
    ):
        self.max_stories = max_stories
        self.comments_per_story = comments_per_story
        self.story_types = story_types or ["topstories", "beststories"]

    def collect(self, limit: int | None = None) -> list[CollectedPost]:
        """Collect top/best stories and their comments."""
        all_posts = []
        max_posts = limit or 10_000
        seen_stories = set()

        for story_type in self.story_types:
            story_ids = self._get_story_ids(story_type)

            for story_id in story_ids:
                if len(all_posts) >= max_posts:
                    break
                if story_id in seen_stories:
                    continue
                seen_stories.add(story_id)

                try:
                    story_posts = self._collect_story(story_id)
                    all_posts.extend(story_posts)
                except Exception as e:
                    logger.debug(f"Error collecting story {story_id}: {e}")
                    continue

            if len(all_posts) >= max_posts:
                break

        logger.info(
            f"HN collection complete: {len(all_posts)} posts "
            f"from {len(seen_stories)} stories"
        )
        return all_posts

    def _get_story_ids(self, story_type: str) -> list[int]:
        """Get list of story IDs from HN."""
        try:
            response = httpx.get(
                f"{HN_API}/{story_type}.json", timeout=10.0
            )
            response.raise_for_status()
            ids = response.json()
            return ids[: self.max_stories]
        except Exception as e:
            logger.error(f"Error fetching {story_type}: {e}")
            return []

    def _collect_story(self, story_id: int) -> list[CollectedPost]:
        """Collect a story and its top comments."""
        posts = []

        # Fetch story
        item = self._get_item(story_id)
        if not item or item.get("type") != "story":
            return posts

        # Collect story text if it's an Ask HN or Show HN with body text
        story_text = item.get("text", "")
        if story_text:
            posts.append(self._item_to_post(item, is_story=True))

        # Collect comments
        comment_ids = item.get("kids", [])
        collected = 0
        for comment_id in comment_ids:
            if collected >= self.comments_per_story:
                break

            comment = self._get_item(comment_id)
            if comment and comment.get("type") == "comment":
                text = comment.get("text", "")
                if text and not comment.get("deleted") and not comment.get("dead"):
                    post = self._item_to_post(comment, parent_story_id=story_id)
                    if post.has_meaningful_text():
                        posts.append(post)
                        collected += 1

        return posts

    def _get_item(self, item_id: int) -> dict | None:
        """Fetch a single HN item."""
        try:
            response = httpx.get(
                f"{HN_API}/item/{item_id}.json", timeout=10.0
            )
            response.raise_for_status()
            return response.json()
        except Exception:
            return None

    def _item_to_post(
        self,
        item: dict,
        is_story: bool = False,
        parent_story_id: int | None = None,
    ) -> CollectedPost:
        """Convert an HN item to a CollectedPost."""
        # HN comments have HTML — strip basic tags
        text = item.get("text", "") or ""
        text = self._strip_html(text)

        # Stories use title, comments use text
        if is_story:
            body = f"{item.get('title', '')} {text}".strip()
        else:
            body = text

        return CollectedPost(
            source_id=f"hn_{item['id']}",
            source_type="hackernews",
            body=body,
            title=item.get("title") if is_story else None,
            created_at=datetime.fromtimestamp(
                item.get("time", 0), tz=timezone.utc
            ),
            author=item.get("by"),
            score=item.get("score", 0) if is_story else None,
            num_comments=item.get("descendants", 0) if is_story else None,
            parent_id=f"hn_{parent_story_id}" if parent_story_id else None,
            demographic_tags=["25-50", "tech", "analytical"],
            language="en",
            url=f"https://news.ycombinator.com/item?id={item['id']}",
        )

    @staticmethod
    def _strip_html(text: str) -> str:
        """Strip basic HTML tags from HN comments."""
        import re
        # Replace <p> with newlines, strip all other tags
        text = re.sub(r"<p>", "\n", text)
        text = re.sub(r"<[^>]+>", "", text)
        # Decode common HTML entities
        text = text.replace("&amp;", "&")
        text = text.replace("&lt;", "<")
        text = text.replace("&gt;", ">")
        text = text.replace("&quot;", '"')
        text = text.replace("&#x27;", "'")
        text = text.replace("&#x2F;", "/")
        return text.strip()

    def validate_config(self) -> list[str]:
        return []  # No auth needed
