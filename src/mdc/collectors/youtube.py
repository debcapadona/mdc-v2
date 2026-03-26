"""
YouTube Comments Collector — Broadest demographic coverage.

Pulls comments from curated channels organized by demographic group.
Uses YouTube Data API v3 (free tier: 10,000 quota units/day).

Quota costs:
  - commentThreads.list: ~3 units per request (20 comments each)
  - search.list: 100 units per request
  - videos.list: 1 unit per request

Strategy: Skip search, go directly to known channels → recent videos → comments.
Budget: ~3,000 comments per quota unit used on comment fetching alone.
"""

import logging
from datetime import datetime, timezone
from typing import Any

from mdc.collectors.base import BaseCollector, CollectedPost
from mdc.config import settings

logger = logging.getLogger(__name__)

# Channels curated by demographic — from v1, refined
# Format: (channel_id, channel_name, [demographic_tags])
DEMOGRAPHIC_CHANNELS = {
    "gen_z": [
        ("UCX6OQ3DkcsbYNE6H8uQQuVA", "MrBeast", ["gen_z", "entertainment"]),
        ("UCZFipeZtQM5CKUjx6grh54g", "Nick DiGiovanni", ["gen_z", "food"]),
        ("UCLtREJY21xRfCuEKvdki1Kw", "H3 Podcast", ["gen_z", "culture"]),
    ],
    "millennials": [
        ("UCV6KDgJskWaEckne5aPA0aQ", "Graham Stephan", ["millennial", "finance"]),
        ("UCbuKcKFfZ4jzRUIL103J1Xg", "Meet Kevin", ["millennial", "finance"]),
        ("UCXuqSBlHAE6Xw-yeJA0Tunw", "Linus Tech Tips", ["millennial", "tech"]),
        ("UClFSU9_bUb4Rc6OYfTt5SPw", "Philip DeFranco", ["millennial", "news"]),
    ],
    "gen_x": [
        ("UCc7W5p7HrfAcjfwVLqKWS1w", "Dave Ramsey", ["gen_x", "finance"]),
        ("UCUtWNBWbFL9We-cdXkiAuJA", "This Old House", ["gen_x", "home"]),
        ("UClz9DP-o5lPrM3DQHmBk0Bw", "Mel Robbins", ["gen_x", "self_help"]),
        ("UCP_L6qPUDLmGQqj8tdGiZ2w", "Dr. Eric Berg", ["gen_x", "health"]),
    ],
    "boomers": [
        ("UCXIJgqnII2ZOINSWNOGFThA", "Fox News", ["boomer", "news", "conservative"]),
        ("UCupvZG-5ko_eiXAupbDfxWw", "CNN", ["boomer", "news", "moderate"]),
        ("UCeY0bbntWzzVIaj2z3QigXg", "NBC News", ["boomer", "news"]),
        ("UC-aWkXF1pP7JNVi5tKxCXpw", "Epic Gardening", ["boomer", "home"]),
        ("UCZ4YcNUHU6FqgTeD5wbjI5Q", "Americas Test Kitchen", ["boomer", "food"]),
    ],
    "finance_mixed": [
        ("UC4a-Gbdw7vOaccHmFo40b9g", "Khan Academy", ["mixed", "education"]),
        ("UCYWOjHweP2V-8kGKmmAmQJQ", "Andrei Jikh", ["millennial", "finance_crypto"]),
    ],
    "news_mixed": [
        ("UCvjAZiwtMUGv_rAlkqTTdVQ", "PBS NewsHour", ["mixed", "news", "moderate"]),
        ("UCZMsvbAhhRblVGXmEXW8TSA", "60 Minutes", ["boomer", "news"]),
        ("UC16niRr50-MSBwiO3YDb3RA", "Bloomberg", ["mixed", "finance_news"]),
    ],
}


class YouTubeCollector(BaseCollector):
    """Collect comments from YouTube via Data API v3."""

    source_type = "youtube"
    display_name = "YouTube Comments"
    demographic_profile = "All ages, broad geographic/political distribution"

    def __init__(
        self,
        api_key: str | None = None,
        videos_per_channel: int = 3,
        comments_per_video: int = 100,
        demographics: list[str] | None = None,
    ):
        self.api_key = api_key or getattr(settings, "youtube_api_key", "")
        self.videos_per_channel = videos_per_channel
        self.comments_per_video = comments_per_video
        self.demographics = demographics  # None = all demographics
        self._quota_used = 0
        self._youtube = None

    @property
    def youtube(self):
        """Lazy-init YouTube API client."""
        if self._youtube is None:
            from googleapiclient.discovery import build
            self._youtube = build("youtube", "v3", developerKey=self.api_key)
        return self._youtube

    def collect(self, limit: int | None = None) -> list[CollectedPost]:
        """
        Collect comments from curated channels across demographics.

        Flow: channels → recent videos → comments
        """
        all_posts = []
        max_posts = limit or 100_000

        channels = self._get_target_channels()
        logger.info(
            f"YouTube collection: {len(channels)} channels, "
            f"{self.videos_per_channel} videos each, "
            f"{self.comments_per_video} comments each"
        )

        for channel_id, channel_name, demo_tags in channels:
            if len(all_posts) >= max_posts:
                break

            if self._quota_used >= 9500:  # Leave buffer
                logger.warning(f"Approaching quota limit ({self._quota_used}/10000), stopping")
                break

            try:
                videos = self._get_recent_videos(channel_id)
                for video_id, video_title in videos[: self.videos_per_channel]:
                    if len(all_posts) >= max_posts:
                        break

                    comments = self._get_comments(video_id, demo_tags, channel_id)
                    all_posts.extend(comments)
                    logger.debug(
                        f"  {channel_name} / {video_title[:40]}: {len(comments)} comments"
                    )

            except Exception as e:
                logger.error(f"Error collecting from {channel_name}: {e}")
                continue

        logger.info(
            f"YouTube collection complete: {len(all_posts)} comments, "
            f"quota used: {self._quota_used}/10000"
        )
        return all_posts

    def _get_target_channels(self) -> list[tuple[str, str, list[str]]]:
        """Get flat list of (channel_id, name, demo_tags) based on config."""
        channels = []
        target_demos = self.demographics or list(DEMOGRAPHIC_CHANNELS.keys())

        for demo in target_demos:
            if demo in DEMOGRAPHIC_CHANNELS:
                channels.extend(DEMOGRAPHIC_CHANNELS[demo])

        return channels

    def _get_recent_videos(self, channel_id: str) -> list[tuple[str, str]]:
        """Get recent video IDs from a channel. Returns [(video_id, title)]."""
        try:
            # playlistItems.list costs ~1 unit
            # Get uploads playlist (replace UC with UU in channel ID)
            uploads_id = "UU" + channel_id[2:]

            response = self.youtube.playlistItems().list(
                part="snippet",
                playlistId=uploads_id,
                maxResults=self.videos_per_channel * 2,  # Fetch extra in case some have no comments
            ).execute()
            self._quota_used += 1

            videos = []
            for item in response.get("items", []):
                vid_id = item["snippet"]["resourceId"]["videoId"]
                title = item["snippet"].get("title", "")
                videos.append((vid_id, title))

            return videos

        except Exception as e:
            logger.debug(f"Error fetching videos for {channel_id}: {e}")
            return []

    def _get_comments(
        self,
        video_id: str,
        demo_tags: list[str],
        channel_id: str,
    ) -> list[CollectedPost]:
        """Get top-level comments from a video."""
        posts = []
        next_page = None
        collected = 0

        while collected < self.comments_per_video:
            try:
                # commentThreads.list costs ~3 units
                request = self.youtube.commentThreads().list(
                    part="snippet",
                    videoId=video_id,
                    maxResults=min(100, self.comments_per_video - collected),
                    order="relevance",
                    textFormat="plainText",
                    pageToken=next_page,
                )
                response = request.execute()
                self._quota_used += 3

                for item in response.get("items", []):
                    snippet = item["snippet"]["topLevelComment"]["snippet"]
                    text = snippet.get("textDisplay", "").strip()

                    if not text:
                        continue

                    # Parse timestamp
                    pub_str = snippet.get("publishedAt", "")
                    try:
                        created_at = datetime.fromisoformat(
                            pub_str.replace("Z", "+00:00")
                        )
                    except (ValueError, AttributeError):
                        created_at = datetime.now(timezone.utc)

                    post = CollectedPost(
                        source_id=f"yt_{item['id']}",
                        source_type="youtube",
                        body=text,
                        created_at=created_at,
                        author=snippet.get("authorDisplayName"),
                        score=snippet.get("likeCount", 0),
                        video_id=video_id,
                        channel_id=channel_id,
                        language="en",  # YouTube API doesn't reliably filter language
                        demographic_tags=demo_tags,
                    )

                    if post.has_meaningful_text():
                        posts.append(post)
                        collected += 1

                next_page = response.get("nextPageToken")
                if not next_page:
                    break

            except Exception as e:
                logger.debug(f"Error fetching comments for {video_id}: {e}")
                break

        return posts

    def estimate_quota_usage(self) -> dict:
        """Estimate how much quota a full collection run will use."""
        channels = self._get_target_channels()
        num_channels = len(channels)
        videos_total = num_channels * self.videos_per_channel
        # 1 unit per channel (playlist fetch) + 3 units per video (comments)
        estimated_quota = num_channels + (videos_total * 3)

        return {
            "channels": num_channels,
            "videos": videos_total,
            "estimated_quota_units": estimated_quota,
            "daily_limit": 10000,
            "percent_of_daily": round(estimated_quota / 10000 * 100, 1),
        }

    def validate_config(self) -> list[str]:
        errors = []
        if not self.api_key:
            errors.append("YOUTUBE_API_KEY not set. Get one at console.cloud.google.com")
        return errors
