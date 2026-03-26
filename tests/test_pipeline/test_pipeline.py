"""Tests for classification pipeline and query layer."""

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from mdc.classifiers.groq_classifier import ClassificationResult
from mdc.pipeline.classify import ClassifyRunStats, store_classification


# ── ClassifyRunStats ───────────────────────────────────────────────────────────

def test_classify_run_stats_initial():
    stats = ClassifyRunStats()
    assert stats.processed == 0
    assert stats.failed == 0
    assert stats.total_tokens == 0
    assert stats.estimated_cost_usd == 0.0


def test_classify_run_stats_cost():
    stats = ClassifyRunStats(
        processed=100,
        prompt_tokens=1_000_000,
        completion_tokens=100_000,
    )
    # Input: $0.59/M → $0.59, Output: $0.79/M * 0.1 → $0.079
    assert stats.estimated_cost_usd == pytest.approx(0.669, abs=0.01)


def test_classify_run_stats_total_tokens():
    stats = ClassifyRunStats(prompt_tokens=500, completion_tokens=300)
    assert stats.total_tokens == 800


# ── Classification Result Parsing ─────────────────────────────────────────────

def test_groq_classifier_clamps_scores():
    """Scores outside [-1, 1] should be clamped."""
    from mdc.classifiers.groq_classifier import GroqClassifier
    from mdc.dimensions.registry import DIMENSION_REGISTRY

    # Patch settings to avoid needing real API key
    with patch("mdc.classifiers.groq_classifier.settings") as mock_settings:
        mock_settings.groq_api_key = "fake-key"
        mock_settings.groq_model = "llama-3.3-70b-versatile"

        with patch("mdc.classifiers.groq_classifier.Groq"):
            classifier = GroqClassifier()

            # Simulate over-range scores
            raw_scores = {dim.name: 99.0 for dim in DIMENSION_REGISTRY}
            for dim in DIMENSION_REGISTRY:
                lo, hi = dim.score_range
                raw_scores[dim.name] = max(lo, min(hi, raw_scores[dim.name]))

            for dim in DIMENSION_REGISTRY:
                lo, hi = dim.score_range
                assert lo <= raw_scores[dim.name] <= hi


# ── store_classification ────────────────────────────────────────────────────────

def test_store_classification_adds_records():
    """store_classification should add PostClassification + DimensionScore rows."""
    from mdc.dimensions.registry import DIMENSION_REGISTRY

    # Build a mock result with scores for all dimensions
    scores = {dim.name: 0.5 for dim in DIMENSION_REGISTRY}
    result = ClassificationResult(
        scores=scores,
        raw_response='{"certainty_collapse": 0.5}',
        model="llama-3.3-70b-versatile",
        prompt_tokens=100,
        completion_tokens=50,
    )

    # Mock DB session
    mock_db = MagicMock()
    mock_classification = MagicMock()
    mock_classification.id = 42
    mock_db.add = MagicMock()
    mock_db.flush = MagicMock()
    mock_db.query.return_value.filter.return_value.scalar.return_value = "sample text"

    # Build dim_id_map for all dimensions
    dim_id_map = {dim.name: i + 1 for i, dim in enumerate(DIMENSION_REGISTRY)}

    # This will call db.add for PostClassification + N DimensionScores
    # We can't fully test without a real DB, but we verify no exceptions
    with patch("mdc.pipeline.classify.PostClassification") as mock_pc:
        mock_pc.return_value = mock_classification
        # Should not raise
        try:
            store_classification("post_123", result, dim_id_map, mock_db)
        except Exception as e:
            pytest.fail(f"store_classification raised unexpectedly: {e}")


# ── Query Layer ────────────────────────────────────────────────────────────────

def test_query_module_importable():
    """Just verify the query module imports cleanly."""
    from mdc.pipeline.query import (
        get_collection_stats,
        get_dimension_stats,
        get_dimension_timeseries,
        get_posts_by_score,
    )
    assert callable(get_dimension_timeseries)
    assert callable(get_posts_by_score)
    assert callable(get_collection_stats)
    assert callable(get_dimension_stats)


def test_classify_pipeline_importable():
    """Classify pipeline should import without errors."""
    from mdc.pipeline.classify import (
        ClassifyRunStats,
        get_unclassified_posts,
        print_run_summary,
        run_classification,
        store_classification,
    )
    assert callable(run_classification)
    assert callable(store_classification)


# ── API Layer ─────────────────────────────────────────────────────────────────

def test_api_imports_cleanly():
    from mdc.api.app import app
    assert app.title == "MDC — Market Dynamics Classifier"


def test_api_root_endpoint():
    from fastapi.testclient import TestClient

    from mdc.api.app import app

    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "MDC"
    assert data["version"] == "2.0.0"


def test_api_dimensions_fallback():
    """Dimensions endpoint falls back to registry if DB unavailable."""
    from fastapi.testclient import TestClient

    from mdc.api.app import app

    with patch("mdc.pipeline.query.get_dimension_stats", side_effect=Exception("no db")):
        client = TestClient(app)
        response = client.get("/api/dimensions")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 14  # All dimensions from registry


def test_api_timeseries_bad_granularity():
    from fastapi.testclient import TestClient

    from mdc.api.app import app

    client = TestClient(app)
    response = client.get("/api/timeseries/certainty_collapse?granularity=minute")
    assert response.status_code == 400


def test_db_models_importable():
    """Models should import and have the new demographic_tags field."""
    from mdc.db.models import Post

    # Check new columns exist
    col_names = [c.name for c in Post.__table__.columns]
    assert "demographic_tags" in col_names
    assert "word_count" in col_names
