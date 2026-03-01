import asyncio
import json

import httpx

from app.config import settings
from app.logger import get_logger, setup_logging

import asyncpg
from app.database import init_db, close_db
from app.models import insert_event
from app.tasks import process_webhook

setup_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)

TELEGRAM_API = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}"


async def delete_webhook() -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(f"{TELEGRAM_API}/deleteWebhook",
                                 json={"drop_pending_updates": False})
        logger.info(f"deleteWebhook: {resp.json()}")


async def get_updates(offset: int | None = None) -> list[dict]:
    params = {"timeout": 30, "limit": 100}
    if offset is not None:
        params["offset"] = offset
    async with httpx.AsyncClient(timeout=40) as client:
        resp = await client.get(f"{TELEGRAM_API}/getUpdates", params=params)
        data = resp.json()
        if not data.get("ok"):
            logger.error(f"getUpdates error: {data}")
            return []
        return data.get("result", [])


async def polling_loop() -> None:
    logger.info("=" * 50)
    logger.info("Bot starting in POLLING mode")
    logger.info("=" * 50)

    await init_db()
    await delete_webhook()

    # Получаем пул для записи в БД
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://",
                                        "postgresql://")
    pool = await asyncpg.create_pool(dsn=dsn, min_size=1, max_size=5)

    offset = None
    while True:
        try:
            updates = await get_updates(offset)

            for update in updates:
                update_id = update.get("update_id")
                offset = update_id + 1

                message = update.get("message", {})
                chat_id = message.get("chat", {}).get("id", "?")
                username = message.get("from", {}).get("username", "?")
                text = message.get("text", "")

                logger.info(
                    f"[POLL] update_id={update_id} chat_id={chat_id} @{username} text={text!r}"
                )

                # Сохраняем в БД — так же как это делает API эндпоинт
                async with pool.acquire() as conn:
                    event = await insert_event(conn, "telegram", update)
                    event_id = str(event["id"])

                logger.info(f"[DB] Event saved | event_id={event_id}")

                # Передаём в Celery — воркер обработает и отправит ответ
                task = process_webhook.delay(event_id, update, "telegram")
                logger.info(f"[QUEUE] task_id={task.id} event_id={event_id}")

        except httpx.ReadTimeout:
            pass
        except Exception as exc:
            logger.error(f"Polling error: {exc}", exc_info=True)
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(polling_loop())
