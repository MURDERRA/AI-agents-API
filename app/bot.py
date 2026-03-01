import httpx

from app.config import settings
from app.logger import get_logger

logger = get_logger(__name__)

TELEGRAM_API = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}"


async def send_message(chat_id: int, text: str) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            f"{TELEGRAM_API}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML"
            },
        )
    if resp.status_code != 200:
        logger.error(
            f"sendMessage failed | chat_id={chat_id} status={resp.status_code} body={resp.text}"
        )
    else:
        logger.info(f"[TG] sent | chat_id={chat_id} chars={len(text)}")


def parse_update(payload: dict) -> dict:
    message = payload.get("message") or payload.get("edited_message", {})
    if not message:
        logger.warning(f"No message in update | keys={list(payload.keys())}")
        return {}

    chat_id = message.get("chat", {}).get("id")
    username = message.get("from", {}).get("username", "unknown")
    text = message.get("text", "")

    command = None
    for entity in message.get("entities", []):
        if entity.get("type") == "bot_command" and entity.get("offset") == 0:
            command = text[:entity["length"]].split("@")[0]
            break

    return {
        "chat_id": chat_id,
        "user_id": message.get("from", {}).get("id"),
        "username": username,
        "text": text,
        "command": command,
        "update_id": payload.get("update_id"),
    }
