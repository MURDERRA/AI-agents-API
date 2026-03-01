import asyncpg

from app.config import settings
from app.logger import get_logger

logger = get_logger(__name__)

# Глобальный пул соединений — создаётся один раз при старте
_pool: asyncpg.Pool | None = None


async def init_db() -> None:
    global _pool
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://",
                                        "postgresql://")
    _pool = await asyncpg.create_pool(dsn=dsn, min_size=2, max_size=10)
    logger.info(f"asyncpg pool created | host={dsn.split('@')[-1]}")
    await _create_tables()


async def close_db() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None
        logger.info("asyncpg pool closed")


async def _create_tables() -> None:
    async with _pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS webhook_events (
                id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                source        VARCHAR(64) NOT NULL,
                raw_payload   JSONB NOT NULL,
                status        VARCHAR(32) NOT NULL DEFAULT 'pending',
                ai_response   TEXT,
                error_message TEXT,
                created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS idx_webhook_events_source ON webhook_events(source);
            CREATE INDEX IF NOT EXISTS idx_webhook_events_status ON webhook_events(status);
        """)
    logger.info("Tables ready")


async def get_conn():
    """FastAPI dependency"""
    async with _pool.acquire() as conn:
        yield conn
