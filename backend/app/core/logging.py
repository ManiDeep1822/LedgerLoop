import logging
import re

SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"gsk_[A-Za-z0-9]{10,}"),
    re.compile(r"re_[A-Za-z0-9_]{10,}"),
    re.compile(r"(postgresql(?:\+\w+)?://[^:\s]+:)[^@\s]+(@)", re.IGNORECASE),
    re.compile(r"(api[_-]?key\s*[=:]\s*)['\"]?[^\s'\"]+['\"]?", re.IGNORECASE),
    re.compile(
        r"(jwt_secret_key|mfa_encryption_key|secret_key)\s*[=:]\s*['\"]?[^\s'\"]+['\"]?",
        re.IGNORECASE,
    ),
]


def redact_secrets(text: str) -> str:
    """Redact known API key and bearer token patterns from log messages."""
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub(
            lambda m: f"{m.group(1)}[REDACTED]" if m.groups() else "[REDACTED]",
            redacted,
        )
    return redacted


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            record.args = tuple(redact_secrets(a) if isinstance(a, str) else a for a in record.args)
        return True


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("ledgerloop")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        handler.addFilter(RedactingFilter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger
