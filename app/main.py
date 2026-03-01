import time
import uuid
import asyncpg
import logging
import json
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request

from app.config import settings
from app.database import init_db, close_db, get_conn
from app.models import insert_event, get_event, list_events
from app.schemas import EventStatusResponse
from app.tasks import process_webhook

from app.logger import setup_logging

setup_logging(settings.LOG_LEVEL)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Webhook Microservice",
    version="0.1.0",
)

# ---------------------------------------------------------------------------
# Middleware — логируем каждый запрос
# ---------------------------------------------------------------------------


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    client_ip = request.client.host if request.client else "unknown"
    logger.info(f"→ {request.method} {request.url.path} | ip={client_ip}")
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.error(f"Unhandled exception in {request.url.path}: {exc}",
                     exc_info=True)
        raise
    ms = (time.perf_counter() - start) * 1000
    logger.info(
        f"← {request.method} {request.url.path} | {response.status_code} | {ms:.1f}ms"
    )
    return response


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


@app.on_event("startup")
async def startup():
    await init_db()
    logger.info("=" * 60)
    logger.info("Webhook Microservice STARTED")
    logger.info("Swagger:  http://0.0.0.0:8100/docs")
    logger.info("Health:   http://0.0.0.0:8100/health")
    logger.info("Telegram: http://0.0.0.0:8100/webhook/telegram")
    logger.info("Events:   http://0.0.0.0:8100/events")
    logger.info("=" * 60)
    logger.info(
        f"TELEGRAM_BOT_TOKEN:      {'✓' if settings.TELEGRAM_BOT_TOKEN else '✗ NOT SET'}"
    )
    logger.info(
        f"TELEGRAM_WEBHOOK_SECRET: {'✓' if settings.TELEGRAM_WEBHOOK_SECRET else '✗ NOT SET'}"
    )
    logger.info(
        f"OPENAI_API_KEY:          {'✓' if settings.OPENAI_API_KEY else '✗ NOT SET'}"
    )
    logger.info("=" * 60)


@app.on_event("shutdown")
async def shutdown():
    await close_db()


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Webhook — Telegram (отдельный endpoint с правильной авторизацией)
# ---------------------------------------------------------------------------


@app.post("/webhook/telegram", status_code=202, tags=["webhooks"])
async def receive_telegram(
        request: Request,
        conn: asyncpg.Connection = Depends(get_conn),
        x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    # Верификация Telegram secret
    if settings.TELEGRAM_WEBHOOK_SECRET:
        if x_telegram_bot_api_secret_token != settings.TELEGRAM_WEBHOOK_SECRET:
            logger.warning(f"[AUTH FAIL] Telegram secret mismatch | "
                           f"got={x_telegram_bot_api_secret_token!r}")
            raise HTTPException(status_code=401,
                                detail="Invalid Telegram webhook secret")

    try:
        body = await request.body()
        payload = json.loads(body)
    except Exception as exc:
        logger.error(f"[TELEGRAM] Failed to parse JSON body: {exc}")
        raise HTTPException(status_code=400, detail="Invalid JSON")

    update_id = payload.get("update_id", "?")
    message = payload.get("message", {})
    chat_id = message.get("chat", {}).get("id", "?")
    username = message.get("from", {}).get("username", "?")
    text = message.get("text", "")
    logger.info(f"[TELEGRAM IN] update_id={update_id} "
                f"chat_id={chat_id} username=@{username} text={text!r}")
    logger.debug(f"[TELEGRAM RAW] {json.dumps(payload, ensure_ascii=False)}")

    try:
        event = await insert_event(conn, "telegram", payload)
        event_id = event["id"]
        logger.info(f"[DB] Event saved | event_id={event_id}")
    except Exception as exc:
        logger.error(f"[DB] Failed to insert event: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="DB error")

    # Кладём в очередь
    task = process_webhook.delay(str(event_id), payload, "telegram")
    logger.info(f"[QUEUE] Task queued | event_id={event_id} task_id={task.id}")

    return {"event_id": str(event_id), "status": "pending"}


# ---------------------------------------------------------------------------
# Webhook — универсальный
# ---------------------------------------------------------------------------


@app.post("/webhook/{source}", status_code=202, tags=["webhooks"])
async def receive_webhook(
        source: str,
        request: Request,
        conn: asyncpg.Connection = Depends(get_conn),
        x_secret_token: str | None = Header(default=None),
):
    if settings.SECRET_TOKEN and x_secret_token != settings.SECRET_TOKEN:
        logger.warning(f"[AUTH FAIL] source={source} token={x_secret_token!r}")
        raise HTTPException(status_code=401, detail="Invalid X-Secret-Token")

    try:
        body = await request.body()
        payload = json.loads(body)
    except Exception as exc:
        logger.error(f"[{source.upper()}] Failed to parse body: {exc}")
        raise HTTPException(status_code=400, detail="Invalid JSON")

    logger.info(f"[{source.upper()} IN] keys={list(payload.keys())}")
    logger.debug(
        f"[{source.upper()} RAW] {json.dumps(payload, ensure_ascii=False)}")

    try:
        event = await insert_event(conn, source, payload)
        event_id = event["id"]
        logger.info(f"[DB] Event saved | source={source} event_id={event_id}")
    except Exception as exc:
        logger.error(f"[DB] Insert failed: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="DB error")

    task = process_webhook.delay(str(event_id), payload, source)
    logger.info(f"[QUEUE] Task queued | event_id={event_id} task_id={task.id}")

    return {"event_id": str(event_id), "status": "pending"}


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


@app.get("/events/{event_id}",
         response_model=EventStatusResponse,
         tags=["events"])
async def get_event_status(
        event_id: uuid.UUID,
        conn: asyncpg.Connection = Depends(get_conn),
):
    event = await get_event(conn, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return EventStatusResponse(**event)


@app.get("/events", response_model=list[EventStatusResponse], tags=["events"])
async def list_all_events(
        limit: int = 20,
        source: str | None = None,
        conn: asyncpg.Connection = Depends(get_conn),
):
    events = await list_events(conn, limit=limit, source=source)
    logger.debug(f"[EVENTS] count={len(events)} source={source}")
    return [EventStatusResponse(**e) for e in events]
