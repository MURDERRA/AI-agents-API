import logging
import logging.handlers
import sys
from pathlib import Path

LOG_DIR = Path("/app/logs")
LOG_DIR.mkdir(parents=True, exist_ok=True)

FORMATTER = logging.Formatter(
    fmt=
    "%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def _file_handler(filename: str,
                  level: int) -> logging.handlers.RotatingFileHandler:
    handler = logging.handlers.RotatingFileHandler(
        LOG_DIR / filename,
        maxBytes=10 * 1024 * 1024,  # 10 MB
        backupCount=5,
        encoding="utf-8",
    )
    handler.setLevel(level)
    handler.setFormatter(FORMATTER)
    return handler


def _stream_handler() -> logging.StreamHandler:
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(FORMATTER)
    return handler


def setup_logging(log_level: str = "INFO") -> None:
    """Вызывается один раз при старте приложения."""
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    # Убираем дублирующиеся хендлеры при hot-reload
    root.handlers.clear()

    root.addHandler(_stream_handler())
    root.addHandler(_file_handler("app.log", logging.DEBUG))
    root.addHandler(_file_handler("errors.log", logging.ERROR))

    # Глушим слишком шумные либы
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    logging.getLogger(__name__).info(
        f"Logging initialized | level={log_level} | log_dir={LOG_DIR}")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
