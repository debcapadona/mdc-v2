"""
Bluesky Jetstream Collector — Primary data source.

Connects to Bluesky's Jetstream WebSocket, collects posts for a
sampling window, filters to English, and returns standardized posts.

No authentication required. Free. Forever.

Public instances:
  - wss://jetstream1.us-east.bsky.network/subscribe
  - wss://jetstream2.us-east.bsky.network/subscribe
  - wss://jetstream1.us-west.bsky.network/subscribe
  - wss://jetstream2.us-west.bsky.network/subscribe
"""

import asyncio
import json
import logging
import time
from datetime import datetime, timezone

import websockets

from mdc.collectors.base import BaseCollector, CollectedPost

logger = logging.getLogger(__name__)

# Official Bluesky Jetstream instances
JETSTREAM_INSTANCES = [
    "wss://jetstream2.us-east.bsky.network/subscribe",
    "wss://jetstream1.us-east.bsky.network/subscribe",
    "wss://jetstream2.us-west.bsky.network/subscribe",
    "wss://jetstream1.us-west.bsky.network/subscribe",
]


class BlueskyCollector(BaseCollector):
    """Collect posts from Bluesky via Jetstream WebSocket."""

    source_type = "bluesky"
    display_name = "Bluesky Jetstream"
    demographic_profile = "18-35, tech/culture/politics, US-heavy, male-skewed 60/40"

    def __init__(
        self,
        sample_seconds: int = 1800,  # 30 minutes default
        max_posts: int = 50000,
        min_words: int = 5,
        instance_url: str | None = None,
    ):
        self.sample_seconds = sample_seconds
        self.max_posts = max_posts
        self.min_words = min_words
        self.instance_url = instance_url or JETSTREAM_INSTANCES[0]

    def collect(self, limit: int | None = None) -> list[CollectedPost]:
        """
        Connect to Jetstream, collect posts for sample_seconds, return results.
        Runs the async collector in an event loop.
        """
        max_posts = limit or self.max_posts
        return asyncio.run(self._collect_async(max_posts))

    async def _collect_async(self, max_posts: int) -> list[CollectedPost]:
        """Async websocket collection loop."""
        posts = []
        url = f"{self.instance_url}?wantedCollections=app.bsky.feed.post"

        start_time = time.time()
        reconnect_attempts = 0
        max_reconnects = 3

        while reconnect_attempts <= max_reconnects:
            try:
                async with websockets.connect(
                    url,
                    ping_interval=30,
                    ping_timeout=10,
                    close_timeout=5,
                ) as ws:
                    logger.info(
                        f"Connected to Jetstream: {self.instance_url} "
                        f"(sampling for {self.sample_seconds}s, max {max_posts} posts)"
                    )
                    reconnect_attempts = 0  # Reset on successful connect

                    while True:
                        # Check time limit
                        elapsed = time.time() - start_time
                        if elapsed >= self.sample_seconds:
                            logger.info(f"Sample window complete: {elapsed:.0f}s")
                            break

                        # Check post limit
                        if len(posts) >= max_posts:
                            logger.info(f"Hit post limit: {max_posts}")
                            break

                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=10.0)
                            post = self._parse_message(raw)
                            if post and post.has_meaningful_text(self.min_words):
                                posts.append(post)

                                # Progress logging every 1000 posts
                                if len(posts) % 1000 == 0:
                                    rate = len(posts) / elapsed if elapsed > 0 else 0
                                    logger.info(
                                        f"Collected {len(posts)} posts "
                                        f"({rate:.0f}/sec, {elapsed:.0f}s elapsed)"
                                    )

                        except asyncio.TimeoutError:
                            continue  # No message in 10s, just loop

            except websockets.ConnectionClosed as e:
                reconnect_attempts += 1
                logger.warning(
                    f"WebSocket closed ({e}), reconnect {reconnect_attempts}/{max_reconnects}"
                )
                if reconnect_attempts <= max_reconnects:
                    await asyncio.sleep(2 ** reconnect_attempts)
                    # Try next instance on reconnect
                    idx = JETSTREAM_INSTANCES.index(self.instance_url) if self.instance_url in JETSTREAM_INSTANCES else -1
                    self.instance_url = JETSTREAM_INSTANCES[(idx + 1) % len(JETSTREAM_INSTANCES)]
                    url = f"{self.instance_url}?wantedCollections=app.bsky.feed.post"
                    logger.info(f"Switching to: {self.instance_url}")

            except Exception as e:
                logger.error(f"Jetstream error: {e}")
                break

        logger.info(
            f"Bluesky collection complete: {len(posts)} posts "
            f"in {time.time() - start_time:.0f}s"
        )
        return posts

    def _parse_message(self, raw: str) -> CollectedPost | None:
        """Parse a Jetstream JSON message into a CollectedPost."""
        try:
            data = json.loads(raw)

            # Only process post creation events
            if data.get("kind") != "commit":
                return None

            commit = data.get("commit", {})
            if commit.get("operation") != "create":
                return None
            if commit.get("collection") != "app.bsky.feed.post":
                return None

            record = commit.get("record", {})
            text = record.get("text", "").strip()
            if not text:
                return None

            # Language filter — only English (or unspecified)
            langs = record.get("langs", [])
            if langs and "en" not in langs:
                return None

            # Extract reply info
            reply = record.get("reply", {})
            parent_uri = reply.get("parent", {}).get("uri") if reply else None

            # Parse timestamp
            created_str = record.get("createdAt", "")
            try:
                created_at = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                created_at = datetime.now(timezone.utc)

            # Build unique ID from DID + record key
            did = data.get("did", "unknown")
            rkey = commit.get("rkey", "unknown")
            source_id = f"bsky_{did}_{rkey}"

            return CollectedPost(
                source_id=source_id,
                source_type="bluesky",
                body=text,
                created_at=created_at,
                author=did,
                parent_id=parent_uri,
                language="en",
                demographic_tags=["18-35", "tech_culture"],
                url=f"https://bsky.app/profile/{did}/post/{rkey}",
            )

        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.debug(f"Parse error: {e}")
            return None

    def validate_config(self) -> list[str]:
        """Bluesky needs nothing — no auth, no API keys."""
        return []
