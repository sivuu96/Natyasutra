from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from site_api.config import get_settings


@lru_cache
def engine() -> Engine:
    url = get_settings().database_url
    if url.startswith("sqlite"):
        # Tests only: one in-memory database shared by every connection.
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800)


def get_db() -> Iterator[Session]:
    session = sessionmaker(bind=engine(), autoflush=False, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
