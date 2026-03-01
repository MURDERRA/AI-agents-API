import os
from dotenv import load_dotenv

from pydantic_settings import BaseSettings

load_dotenv()


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://user:password@localhost:5432/webhooks")

    # Redis / Celery
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL",
                                       "redis://localhost:6379/0")
    CELERY_RESULT_BACKEND: str = os.getenv("CELERY_RESULT_BACKEND",
                                           "redis://localhost:6379/1")

    # App
    SECRET_TOKEN: str = os.getenv("SECRET_TOKEN", "change-me-in-production")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    # AI Agent
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_WEBHOOK_SECRET: str = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")

    NGROK_TOKEN: str = os.getenv("NGROK_TOKEN", "")

    model_config = {
        "env_file": ".env",
        "extra": "ignore",
    }


settings = Settings()
