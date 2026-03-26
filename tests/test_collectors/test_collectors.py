"""Tests for the collector system."""

from datetime import datetime, timezone

from mdc.collectors.base import CollectedPost
from mdc.collectors.bluesky import BlueskyCollector
from mdc.collectors.hackernews import HackerNewsCollector
from mdc.collectors.reddit import PullPushCollector, RedditCollector
from mdc.collectors.youtube import YouTubeCollector
from mdc.pipeline.collect import COLLECTOR_REGISTRY, get_collector


def test_collector_registry_has_all_sources():
    expected = {"bluesky", "youtube", "reddit", "pullpush", "hackernews"}
    assert set(COLLECTOR_REGISTRY.keys()) == expected


def test_get_collector_by_name():
    collector = get_collector("bluesky")
    assert isinstance(collector, BlueskyCollector)
    assert collector.source_type == "bluesky"


def test_get_collector_unknown_raises():
    import pytest
    with pytest.raises(ValueError, match="Unknown collector"):
        get_collector("myspace")


def test_all_collectors_have_required_properties():
    for name, cls in COLLECTOR_REGISTRY.items():
        inst = cls()
        assert inst.source_type, f"{name} missing source_type"
        assert inst.display_name, f"{name} missing display_name"
        assert inst.demographic_profile, f"{name} missing demographic_profile"


def test_bluesky_needs_no_config():
    collector = BlueskyCollector()
    errors = collector.validate_config()
    assert errors == []


def test_reddit_needs_credentials():
    collector = RedditCollector(client_id="", client_secret="")
    errors = collector.validate_config()
    assert len(errors) == 2


def test_pullpush_needs_no_config():
    collector = PullPushCollector()
    errors = collector.validate_config()
    assert errors == []


def test_hackernews_needs_no_config():
    collector = HackerNewsCollector()
    errors = collector.validate_config()
    assert errors == []


def test_youtube_needs_api_key():
    collector = YouTubeCollector(api_key="")
    errors = collector.validate_config()
    assert len(errors) == 1
    assert "YOUTUBE_API_KEY" in errors[0]


def test_collected_post_meaningful_text():
    post = CollectedPost(
        source_id="test1",
        source_type="test",
        body="This has enough words to be meaningful",
        created_at=datetime.now(timezone.utc),
    )
    assert post.has_meaningful_text(min_words=5)


def test_collected_post_too_short():
    post = CollectedPost(
        source_id="test2",
        source_type="test",
        body="too short",
        created_at=datetime.now(timezone.utc),
    )
    assert not post.has_meaningful_text(min_words=5)


def test_collected_post_empty_body():
    post = CollectedPost(
        source_id="test3",
        source_type="test",
        body="",
        created_at=datetime.now(timezone.utc),
    )
    assert not post.has_meaningful_text()


def test_bluesky_parse_message():
    """Test Bluesky message parsing with a realistic Jetstream payload."""
    collector = BlueskyCollector()

    raw = '''{
        "did": "did:plc:abc123",
        "time_us": 1702829400000000,
        "kind": "commit",
        "commit": {
            "rev": "3abc",
            "operation": "create",
            "collection": "app.bsky.feed.post",
            "rkey": "xyz789",
            "record": {
                "$type": "app.bsky.feed.post",
                "text": "I genuinely cannot believe how fast things are moving right now",
                "createdAt": "2025-12-17T12:00:00Z",
                "langs": ["en"]
            }
        }
    }'''

    post = collector._parse_message(raw)
    assert post is not None
    assert post.source_type == "bluesky"
    assert "genuinely cannot believe" in post.body
    assert post.language == "en"
    assert post.author == "did:plc:abc123"


def test_bluesky_filters_non_english():
    collector = BlueskyCollector()

    raw = '''{
        "did": "did:plc:abc123",
        "kind": "commit",
        "commit": {
            "operation": "create",
            "collection": "app.bsky.feed.post",
            "rkey": "xyz789",
            "record": {
                "text": "Bonjour le monde",
                "createdAt": "2025-12-17T12:00:00Z",
                "langs": ["fr"]
            }
        }
    }'''

    post = collector._parse_message(raw)
    assert post is None


def test_bluesky_ignores_non_post_events():
    collector = BlueskyCollector()

    # Like event, not a post
    raw = '''{
        "did": "did:plc:abc123",
        "kind": "commit",
        "commit": {
            "operation": "create",
            "collection": "app.bsky.feed.like",
            "rkey": "xyz789",
            "record": {}
        }
    }'''

    post = collector._parse_message(raw)
    assert post is None


def test_hn_strip_html():
    result = HackerNewsCollector._strip_html(
        '<p>This is a <a href="http://example.com">link</a> &amp; stuff</p>'
    )
    assert "<" not in result or result.count("<") == 0  # No HTML tags
    assert "&" in result  # Entity decoded
    assert "link" in result


def test_youtube_quota_estimate():
    collector = YouTubeCollector(api_key="fake")
    estimate = collector.estimate_quota_usage()
    assert "estimated_quota_units" in estimate
    assert "daily_limit" in estimate
    assert estimate["daily_limit"] == 10000
    assert estimate["estimated_quota_units"] < 10000  # Should fit in daily quota
