import json
import time
import uuid

import asyncio
import psycopg2
import psycopg2.extras
from celery import Celery
from openai import OpenAI

from app.config import settings
from app.logger import get_logger

logger = get_logger(__name__)

celery_app = Celery(
    "webhook_worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


def get_pg_conn():
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://",
                                        "postgresql://")
    return psycopg2.connect(dsn, cursor_factory=psycopg2.extras.RealDictCursor)


def db_update_status(conn,
                     event_id: str,
                     status: str,
                     ai_response: str | None = None,
                     error_message: str | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE webhook_events SET status=%s, ai_response=%s, error_message=%s, updated_at=NOW() WHERE id=%s::uuid",
            (status, ai_response, error_message, event_id),
        )
    conn.commit()
    logger.debug(f"DB | event_id={event_id} status={status}")


@celery_app.task(bind=True, max_retries=3, default_retry_delay=10)
def process_webhook(self, event_id: str, payload: dict, source: str):
    logger.info(
        f"[TASK] start | event_id={event_id} source={source} attempt={self.request.retries + 1}"
    )
    conn = get_pg_conn()
    try:
        db_update_status(conn, event_id, "processing")
        start = time.perf_counter()

        ai_response = process_telegram(
            payload) if source == "telegram" else call_openai(str(payload))

        db_update_status(conn, event_id, "done", ai_response=ai_response)
        logger.info(
            f"[TASK] done | event_id={event_id} elapsed={time.perf_counter() - start:.2f}s"
        )
        return {"event_id": event_id, "status": "done"}

    except Exception as exc:
        logger.error(
            f"[TASK] failed | event_id={event_id} error={type(exc).__name__}: {exc}",
            exc_info=True)
        try:
            db_update_status(conn, event_id, "failed", error_message=str(exc))
        except Exception as e:
            logger.error(f"DB write error status failed: {e}", exc_info=True)
        raise self.retry(exc=exc, countdown=2**self.request.retries * 10)
    finally:
        conn.close()


def process_telegram(payload: dict) -> str:
    from app.bot import parse_update, send_message

    update = parse_update(payload)
    chat_id = update.get("chat_id")
    text = update.get("text", "")
    command = update.get("command")
    username = update.get("username", "unknown")

    logger.info(
        f"[TG] chat_id={chat_id} @{username} command={command!r} text={text!r}"
    )

    if not chat_id:
        logger.error("[TG] no chat_id")
        return "no chat_id"

    if command == "/start":
        reply = f"Привет, @{username}! 👋\n\nЯ AI-бот. Напиши мне что-нибудь и я отвечу.\n\n/start — это сообщение\n/help — помощь"
        asyncio.run(send_message(chat_id, reply))
        return reply

    if command == "/help":
        reply = "Напиши любое сообщение — передам в OpenAI и отвечу.\n/message <текст> — явный запрос."
        asyncio.run(send_message(chat_id, reply))
        return reply

    if command == "/message":
        text = text[len("/message"):].strip()

    if not text or text.startswith("/"):
        asyncio.run(send_message(chat_id, "Напиши что-нибудь 🤔"))
        return "empty"

    ai_reply = call_openai(text)
    asyncio.run(send_message(chat_id, ai_reply))
    return ai_reply


def call_openai(text: str) -> str:
    logger.info(f"[OPENAI] request | text={text[:120]!r}")
    client = OpenAI(api_key=settings.OPENAI_API_KEY)
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{
            "role": "user",
            "content": text
        }],
    )
    result = response.choices[0].message.content or ""
    logger.info(f"[OPENAI] response | preview={result[:120]!r}")
    return result
