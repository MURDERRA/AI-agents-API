import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class WebhookPayload(BaseModel):
    """Универсальная схема входящего вебхука — принимаем любой JSON."""

    model_config = {"extra": "allow"}


class WebhookResponse(BaseModel):
    event_id: uuid.UUID
    status: str
    message: str


class EventStatusResponse(BaseModel):
    id: uuid.UUID
    source: str
    status: str
    ai_response: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
