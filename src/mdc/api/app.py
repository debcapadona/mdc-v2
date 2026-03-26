"""
MDC API — FastAPI application.

Endpoints:
    GET /                                   — Status
    GET /health                             — Health check
    GET /api/stats                          — Collection + classification stats
    GET /api/dimensions                     — All dimensions with live score stats
    GET /api/timeseries/{dimension}         — Daily/weekly scores for a dimension
    GET /api/posts/{dimension}              — Posts with extreme scores
"""

from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="MDC — Market Dynamics Classifier",
    description="Collective intuition detection through linguistic drift",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {
        "name": "MDC",
        "version": "2.0.0",
        "status": "running",
        "description": "Collective intuition detection through linguistic drift",
    }


@app.get("/health")
def health():
    try:
        from mdc.pipeline.query import get_collection_stats
        stats = get_collection_stats()
        return {"status": "ok", "total_posts": stats["total_posts"]}
    except Exception as e:
        return {"status": "degraded", "error": str(e)}


@app.get("/api/stats")
def get_stats():
    from mdc.pipeline.query import get_collection_stats
    try:
        return get_collection_stats()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/dimensions")
def get_dimensions():
    from mdc.pipeline.query import get_dimension_stats
    try:
        return get_dimension_stats()
    except Exception as e:
        from mdc.dimensions.registry import DIMENSION_REGISTRY
        return [
            {
                "name": dim.name,
                "display_name": dim.display_name,
                "description": dim.description,
                "score_range": list(dim.score_range),
                "stats": {"count": 0},
            }
            for dim in DIMENSION_REGISTRY
        ]


@app.get("/api/timeseries/{dimension_name}")
def get_timeseries(
    dimension_name: str,
    start: Optional[str] = Query(None, description="ISO date, e.g. 2025-01-01"),
    end: Optional[str] = Query(None, description="ISO date, e.g. 2025-06-01"),
    source: Optional[str] = Query(None, description="bluesky|hackernews|youtube|pullpush"),
    granularity: str = Query("day", description="day|week"),
):
    from mdc.pipeline.query import get_dimension_timeseries

    start_dt = datetime.fromisoformat(start) if start else None
    end_dt = datetime.fromisoformat(end) if end else None

    if granularity not in ("day", "week"):
        raise HTTPException(status_code=400, detail="granularity must be 'day' or 'week'")

    try:
        data = get_dimension_timeseries(
            dimension_name=dimension_name,
            start_date=start_dt,
            end_date=end_dt,
            source=source,
            granularity=granularity,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if not data:
        raise HTTPException(
            status_code=404,
            detail=f"No data for dimension '{dimension_name}'. Check name or collect+classify first.",
        )

    return {
        "dimension": dimension_name,
        "source": source,
        "granularity": granularity,
        "data_points": len(data),
        "data": data,
    }


@app.get("/api/posts/{dimension_name}")
def get_posts_by_dimension(
    dimension_name: str,
    min_score: float = Query(0.5, description="Minimum score"),
    max_score: float = Query(1.0, description="Maximum score"),
    limit: int = Query(20, le=100),
    source: Optional[str] = Query(None),
    start: Optional[str] = Query(None),
    end: Optional[str] = Query(None),
):
    from mdc.pipeline.query import get_posts_by_score

    start_dt = datetime.fromisoformat(start) if start else None
    end_dt = datetime.fromisoformat(end) if end else None

    try:
        posts = get_posts_by_score(
            dimension_name=dimension_name,
            min_score=min_score,
            max_score=max_score,
            limit=limit,
            source=source,
            start_date=start_dt,
            end_date=end_dt,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {
        "dimension": dimension_name,
        "filter": {"min_score": min_score, "max_score": max_score, "source": source},
        "count": len(posts),
        "posts": posts,
    }
