from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import DATABASE_URL
from app.models import Base

# NullPool: a fresh asyncpg connection per checkout, never reused across
# checkouts. Costs a little latency versus a real connection pool, which is
# a non-issue at this app's traffic. What it buys: asyncpg connections are
# bound to the event loop that created them, and pytest-asyncio repeatedly
# stops and restarts the *same* loop object between fixture/test steps —
# which corrupts a pooled connection's protocol state the moment it's
# reused across one of those stop/restart cycles (a real, reproducible
# failure, not a hypothetical one — it's what motivated this). NullPool
# sidesteps the whole class of bug by never reusing a connection across a
# suspend point in the first place. A production deployment under
# sustained load would likely front Postgres with pgbouncer rather than
# rely on SQLAlchemy's in-process pool anyway.
engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    """Create tables if they don't exist. A take-home-scoped stand-in for
    real migrations — see the README for what Alembic would replace this
    with at production scope."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
