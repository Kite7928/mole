import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import settings

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(api[_-]?key|app[_-]?secret|access[_-]?token|authorization|cookie)\s*([=:])\s*([^\s,;}&]+)"
)


def redact_secrets(message: str) -> str:
    """Remove credential values before a record reaches any application handler."""
    return _SECRET_ASSIGNMENT.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", str(message))


class SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_secrets(record.getMessage())
        record.args = ()
        return True


def setup_logger(name: str = "app") -> logging.Logger:
    log_dir = Path(settings.LOG_FILE).parent
    log_dir.mkdir(parents=True, exist_ok=True)
    configured_logger = logging.getLogger(name)
    configured_logger.setLevel(getattr(logging, settings.LOG_LEVEL))
    if configured_logger.handlers:
        return configured_logger

    detailed = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
    simple = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
    redaction_filter = SecretRedactionFilter()

    file_handler = RotatingFileHandler(settings.LOG_FILE, maxBytes=settings.LOG_MAX_BYTES, backupCount=settings.LOG_BACKUP_COUNT, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(detailed)
    file_handler.addFilter(redaction_filter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(getattr(logging, settings.LOG_LEVEL))
    console_handler.setFormatter(simple)
    console_handler.addFilter(redaction_filter)

    configured_logger.addHandler(file_handler)
    configured_logger.addHandler(console_handler)
    return configured_logger


logger = setup_logger()
