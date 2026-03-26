"""
Reddit Collector — Free tier, threaded discussions.

Uses Reddit's free API (100 requests/min with OAuth).
Pulls top posts + comments from curated subreddits daily.

Also supports PullPush as a fallback for historical data.
"""

import logging
import time
from datetime import datetime, timezone

import httpx

from mdc.collectors.base import BaseCollector, CollectedPost
from mdc.config import settings

logger = logging.getLogger(__name__)

# Subreddits curated by topic/demographic
SUBREDDIT_CONFIG = {
    # General news/culture (broad demographic)
    "news": {
        "subs": ["worldnews", "news", "politics"],
        "demo_tags": ["mixed", "news"],
    },
    # Finance/markets (25-55, finance-interested)
    "finance": {
        "subs": ["investing", "stocks", "personalfinance", "economics"],
        "demo_tags": ["25-55", "finance"],
    },
    # Crypto (18-40, tech-forward)
    "crypto": {
        "subs": ["CryptoCurrency", "bitcoin", "ethereum"],
        "demo_tags": ["18-40", "crypto", "tech"],
    },
    # Tech/future (18-45, tech-oriented)
    "tech": {
        "subs": ["technology", "Futurology", "science"],
        "demo_tags": ["18-45", "tech"],
    },
    # Sentiment canaries (collapse-aware, prepper, labor)
    "canary": {
        "subs": ["collapse", "PrepperIntel", "antiwork", "LateStageCapitalism"],
        "demo_tags": ["mixed", "sentiment_canary"],
    },
    # General culture (broad)
    "culture": {
        "subs": ["AskReddit", "TrueOffMyChest", "NoStupidQuestions"],
        "demo_tags": ["mixed", "culture"],
    },
}


class RedditCollector(BaseCollector):
    """Collect posts and comments from Reddit's free API."""

    source_type = "reddit"
    display_name = "Reddit"
    demographic_profile = "18-45, varied by subreddit, US-heavy"

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        user_agent: str | None = None,
        posts_per_sub: int = 25,
        comments_per_post: int = 50,
        categories: list[str] | None = None,
    ):
        self.client_id = client_id or settings.reddit_client_id
        self.client_secret = client_secret or settings.reddit_client_secret
        self.user_agent = user_agent or settings.reddit_user_agent
        self.posts_per_sub = posts_per_sub
        self.comments_per_post = comments_per_post
        self.categories = categories  # None = all categories
        self._token = None
        self._token_expires = 0
        self._request_count = 0
        self._last_request_time = 0

    def collect(self, limit: int | None = None) -> list[CollectedPost]:
        """Collect comments from curated subreddits."""
        all_posts = []
        max_posts = limit or 50_000

        subs = self._get_target_subreddits()
        logger.info(f"Reddit collection: {len(subs)} subreddits")

        for sub_name, demo_tags in subs:
            if len(all_posts) >= max_posts:
                break

            try:
                comments = self._collect_subreddit(sub_name, demo_tags)
                all_posts.extend(comments)
                logger.info(f"  r/{sub_name}: {len(comments)} comments")
            except Exception as e:
                logger.error(f"Error collecting r/{sub_name}: {e}")
                continue

        logger.info(
            f"Reddit collection complete: {len(all_posts)} comments "
            f"from {len(subs)} subreddits"
        )
        return all_posts

    def _get_target_subreddits(self) -> list[tuple[str, list[str]]]:
        """Get flat list of (subreddit_name, demo_tags)."""
        result = []
        categories = self.categories or list(SUBREDDIT_CONFIG.keys())

        for cat in categories:
            if cat in SUBREDDIT_CONFIG:
                config = SUBREDDIT_CONFIG[cat]
                for sub in config["subs"]:
                    result.append((sub, config["demo_tags"]))

        return result

    def _collect_subreddit(
        self, subreddit: str, demo_tags: list[str]
    ) -> list[CollectedPost]:
        """Get hot posts from a subreddit, then fetch their comments."""
        posts = []

        # Get hot posts
        listing = self._api_get(
            f"https://oauth.reddit.com/r/{subreddit}/hot",
            params={"limit": self.posts_per_sub},
        )

        if not listing:
            return posts

        for post_data in listing.get("data", {}).get("children", []):
            pd = post_data.get("data", {})
            post_id = pd.get("id", "")

            # Collect the post itself if it has text
            selftext = pd.get("selftext", "").strip()
            if selftext and selftext != "[removed]" and selftext != "[deleted]":
                posts.append(
                    CollectedPost(
                        source_id=f"reddit_post_{post_id}",
                        source_type="reddit",
                        body=selftext,
                        title=pd.get("title", ""),
                        created_at=datetime.fromtimestamp(
                            pd.get("created_utc", 0), tz=timezone.utc
                        ),
                        author=pd.get("author"),
                        score=pd.get("score", 0),
                        num_comments=pd.get("num_comments", 0),
                        subreddit=subreddit,
                        demographic_tags=demo_tags,
                        language="en",
                        url=f"https://reddit.com{pd.get('permalink', '')}",
                    )
                )

            # Get comments for this post
            try:
                comments = self._get_post_comments(post_id, subreddit, demo_tags)
                posts.extend(comments)
            except Exception as e:
                logger.debug(f"Error fetching comments for {post_id}: {e}")

        return posts

    def _get_post_comments(
        self, post_id: str, subreddit: str, demo_tags: list[str]
    ) -> list[CollectedPost]:
        """Fetch top comments for a post."""
        posts = []

        response = self._api_get(
            f"https://oauth.reddit.com/r/{subreddit}/comments/{post_id}",
            params={"limit": self.comments_per_post, "sort": "top", "depth": 2},
        )

        if not response or not isinstance(response, list) or len(response) < 2:
            return posts

        # response[1] contains the comment listing
        comments_listing = response[1].get("data", {}).get("children", [])

        for comment_data in comments_listing:
            if comment_data.get("kind") != "t1":
                continue

            cd = comment_data.get("data", {})
            body = cd.get("body", "").strip()

            if not body or body in ("[removed]", "[deleted]"):
                continue

            post = CollectedPost(
                source_id=f"reddit_comment_{cd.get('id', '')}",
                source_type="reddit",
                body=body,
                created_at=datetime.fromtimestamp(
                    cd.get("created_utc", 0), tz=timezone.utc
                ),
                author=cd.get("author"),
                score=cd.get("score", 0),
                parent_id=f"reddit_post_{post_id}",
                subreddit=subreddit,
                demographic_tags=demo_tags,
                language="en",
            )

            if post.has_meaningful_text():
                posts.append(post)

        return posts

    def _api_get(self, url: str, params: dict | None = None) -> dict | list | None:
        """Make an authenticated Reddit API request with rate limiting."""
        self._ensure_token()
        self._rate_limit()

        try:
            response = httpx.get(
                url,
                params=params,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "User-Agent": self.user_agent,
                },
                timeout=15.0,
            )
            self._request_count += 1
            self._last_request_time = time.time()

            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                logger.warning(f"Rate limited, sleeping {retry_after}s")
                time.sleep(retry_after)
                return self._api_get(url, params)  # Retry once

            response.raise_for_status()
            return response.json()

        except httpx.HTTPError as e:
            logger.error(f"Reddit API error: {e}")
            return None

    def _ensure_token(self):
        """Get or refresh OAuth token."""
        if self._token and time.time() < self._token_expires:
            return

        response = httpx.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(self.client_id, self.client_secret),
            data={"grant_type": "client_credentials"},
            headers={"User-Agent": self.user_agent},
            timeout=10.0,
        )
        response.raise_for_status()
        data = response.json()

        self._token = data["access_token"]
        self._token_expires = time.time() + data.get("expires_in", 3600) - 60

    def _rate_limit(self):
        """Enforce rate limiting: stay well under 100 req/min."""
        # Target ~60 req/min to be safe
        min_interval = 1.0
        elapsed = time.time() - self._last_request_time
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)

    def validate_config(self) -> list[str]:
        errors = []
        if not self.client_id:
            errors.append("REDDIT_CLIENT_ID not set")
        if not self.client_secret:
            errors.append("REDDIT_CLIENT_SECRET not set")
        return errors


class PullPushCollector(BaseCollector):
    """
    Fallback Reddit collector using PullPush.io archive.
    No auth required. Rate limited to 15 req/min.
    Good for historical data, not real-time.
    """

    source_type = "reddit_archive"
    display_name = "PullPush (Reddit Archive)"
    demographic_profile = "Same as Reddit — historical data"

    BASE_URL = "https://api.pullpush.io/reddit"

    def __init__(
        self,
        subreddits: list[str] | None = None,
        comments_per_sub: int = 1000,
    ):
        self.subreddits = subreddits or [
            "technology", "worldnews", "investing", "CryptoCurrency",
            "collapse", "stocks", "bitcoin", "Futurology",
        ]
        self.comments_per_sub = comments_per_sub
        self._last_request = 0

    def collect(self, limit: int | None = None) -> list[CollectedPost]:
        """Pull recent comments from PullPush archive."""
        all_posts = []
        max_posts = limit or 10_000

        for sub in self.subreddits:
            if len(all_posts) >= max_posts:
                break

            try:
                comments = self._fetch_comments(sub)
                all_posts.extend(comments)
                logger.info(f"  PullPush r/{sub}: {len(comments)} comments")
            except Exception as e:
                logger.error(f"PullPush error for r/{sub}: {e}")

        return all_posts

    def _fetch_comments(self, subreddit: str) -> list[CollectedPost]:
        """Fetch recent comments from a subreddit via PullPush."""
        self._rate_limit()

        response = httpx.get(
            f"{self.BASE_URL}/search/comment/",
            params={
                "subreddit": subreddit,
                "size": min(self.comments_per_sub, 100),
                "sort": "desc",
            },
            timeout=30.0,
        )
        response.raise_for_status()
        self._last_request = time.time()

        posts = []
        for item in response.json().get("data", []):
            body = item.get("body", "").strip()
            if not body or body in ("[removed]", "[deleted]"):
                continue

            post = CollectedPost(
                source_id=f"pp_{item.get('id', '')}",
                source_type="reddit_archive",
                body=body,
                created_at=datetime.fromtimestamp(
                    item.get("created_utc", 0), tz=timezone.utc
                ),
                author=item.get("author"),
                score=item.get("score", 0),
                subreddit=subreddit,
                demographic_tags=["mixed"],
                language="en",
            )
            if post.has_meaningful_text():
                posts.append(post)

        return posts

    def _rate_limit(self):
        """PullPush: 15 req/min hard limit."""
        elapsed = time.time() - self._last_request
        if elapsed < 4.0:  # ~15 req/min
            time.sleep(4.0 - elapsed)

    def validate_config(self) -> list[str]:
        return []  # No auth needed
