"""Async SQLAlchemy 2.0 database engine and session management."""

from typing import AsyncGenerator
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from app.config import get_settings
from app.db.models import Base


def _normalize_postgres_url(raw_url: str) -> tuple[str, dict]:
    """Ensure asyncpg driver and convert sslmode/channel_binding query params for asyncpg."""
    url = raw_url
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    connect_args: dict = {}
    if "sslmode" in qs:
        ssl_val = qs.pop("sslmode")[0]
        if ssl_val in ("require", "verify-ca", "verify-full"):
            connect_args["ssl"] = "require"
    qs.pop("channel_binding", None)

    new_query = urlencode({k: v[0] for k, v in qs.items()})
    clean_url = urlunparse(parsed._replace(query=new_query))
    return clean_url, connect_args


def build_engine(database_url: str | None = None) -> AsyncEngine:
    settings = get_settings()
    url = database_url or settings.database_url

    if url.startswith("postgresql") or url.startswith("postgres://"):
        clean_url, connect_args = _normalize_postgres_url(url)
        # Neon Serverless PostgreSQL configuration
        return create_async_engine(
            clean_url,
            echo=False,
            pool_pre_ping=True,
            pool_recycle=300,
            pool_size=5,
            max_overflow=10,
            connect_args=connect_args,
        )

    # Local SQLite fallback for zero-config demo & pytest
    return create_async_engine(
        url,
        echo=False,
        pool_pre_ping=True,
    )


engine: AsyncEngine = build_engine()
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db(target_engine: AsyncEngine | None = None) -> None:
    eng = target_engine or engine
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
