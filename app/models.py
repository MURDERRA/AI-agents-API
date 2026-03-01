import json
import uuid
from datetime import datetime
from typing import Any

import asyncpg

from app.logger import get_logger

logger = get_logger(__name__)


async def insert_event(conn: asyncpg.Connection, source: str,
                       payload: dict) -> dict:
    row = await conn.fetchrow(
        """
        INSERT INTO webhook_events (source, raw_payload, status)
        VALUES ($1, $2::jsonb, 'pending')
        RETURNING id, source, raw_payload, status, ai_response, error_message, created_at, updated_at
        """,
        source,
        json.dumps(payload),
    )
    return dict(row)


async def get_event(conn: asyncpg.Connection,
                    event_id: uuid.UUID) -> dict | None:
    row = await conn.fetchrow("SELECT * FROM webhook_events WHERE id = $1",
                              event_id)
    return dict(row) if row else None


async def list_events(conn: asyncpg.Connection,
                      limit: int = 20,
                      source: str | None = None) -> list[dict]:
    if source:
        rows = await conn.fetch(
            "SELECT * FROM webhook_events WHERE source = $1 ORDER BY created_at DESC LIMIT $2",
            source,
            limit,
        )
    else:
        rows = await conn.fetch(
            "SELECT * FROM webhook_events ORDER BY created_at DESC LIMIT $1",
            limit,
        )
    return [dict(r) for r in rows]
