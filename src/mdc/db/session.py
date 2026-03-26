"""
Database session management.

Usage:
    from mdc.db.session import get_db, engine

    # In FastAPI endpoints (dependency injection):
    def my_endpoint(db: Session = Depends(get_db)):
        ...

    # In scripts/pipelines (context manager):
    with get_db_session() as db:
        ...
"""

from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from mdc.config import settings

engine = create_engine(
    settings.database_url,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,  # Verify connections before use
    echo=settings.is_dev,  # Log SQL in dev mode
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def get_db():
    """FastAPI dependency — yields a session, closes on completion."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_db_session() -> Session:
    """Context manager for scripts and pipelines."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
