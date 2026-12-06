"""Отправка электронной почты: SMTP или демо-режим с сохранением письма в .eml.

Параметры SMTP читаются из .env (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM).
Если сервер не настроен, письмо целиком сохраняется в data/outbox — его можно открыть
двойным щелчком в почтовом клиенте и показать на защите.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from app import config

logger = logging.getLogger(__name__)
SMTP_TIMEOUT = 20
DEFAULT_PORT = 587
SSL_PORT = 465


class EmailError(Exception):
    """Ошибка отправки с сообщением для пользователя."""


@dataclass
class SendResult:
    """Итог отправки: через SMTP или сохранено в папку outbox."""

    delivered: bool
    message: str
    saved_path: Path | None = None


def smtp_settings() -> dict | None:
    """Прочитать настройки SMTP; None — если сервер не задан."""
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        return None
    user = os.getenv("SMTP_USER", "").strip()
    return {
        "host": host,
        "port": int(os.getenv("SMTP_PORT", str(DEFAULT_PORT)) or DEFAULT_PORT),
        "user": user,
        "password": os.getenv("SMTP_PASSWORD", ""),
        "sender": os.getenv("SMTP_FROM", "").strip() or user,
    }


def is_configured() -> bool:
    """Настроен ли реальный SMTP-сервер."""
    return smtp_settings() is not None


def build_message(
    to: str, subject: str, body: str, attachments: list[Path] | None = None, sender: str | None = None
) -> EmailMessage:
    """Собрать письмо с текстом и вложениями."""
    msg = EmailMessage()
    msg["From"] = sender or formataddr((config.APP_NAME, "noreply@zhetkizpro.kz"))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = datetime.now().astimezone().strftime("%a, %d %b %Y %H:%M:%S %z")
    msg["Message-ID"] = make_msgid(domain="zhetkizpro.kz")
    msg.set_content(body)
    for path in attachments or []:
        path = Path(path)
        mime, _ = mimetypes.guess_type(path.name)
        maintype, subtype = (mime or "application/octet-stream").split("/", 1)
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
    return msg


def send_email(to: str, subject: str, body: str, attachments: list[Path] | None = None) -> SendResult:
    """Отправить письмо. Ошибки сети и авторизации превращаются в EmailError."""
    settings = smtp_settings()
    if settings is None:
        return _save_to_outbox(build_message(to, subject, body, attachments))
    msg = build_message(to, subject, body, attachments, settings["sender"])
    try:
        context = ssl.create_default_context()
        if settings["port"] == SSL_PORT:
            server = smtplib.SMTP_SSL(settings["host"], settings["port"], timeout=SMTP_TIMEOUT, context=context)
        else:
            server = smtplib.SMTP(settings["host"], settings["port"], timeout=SMTP_TIMEOUT)
        with server:
            if settings["port"] != SSL_PORT:
                server.starttls(context=context)
            if settings["user"]:
                server.login(settings["user"], settings["password"])
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        logger.warning("SMTP: ошибка авторизации: %s", exc)
        raise EmailError("Пошта серверіне кіру мүмкін болмады: логин немесе құпия сөз қате") from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise EmailError("Сервер алушының мекенжайын қабылдамады") from exc
    except (smtplib.SMTPException, OSError) as exc:
        logger.warning("SMTP: письмо не отправлено: %s", exc)
        raise EmailError("Хат жіберілмеді: пошта серверімен байланыс жоқ") from exc
    logger.info("Письмо отправлено: %s · %s", to, subject)
    return SendResult(True, f"Хат {to} мекенжайына жіберілді")


def _save_to_outbox(msg: EmailMessage) -> SendResult:
    """Демо-режим: сохранить письмо в data/outbox/*.eml."""
    config.OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    path = config.OUTBOX_DIR / f"{datetime.now():%Y%m%d_%H%M%S_%f}.eml"
    path.write_bytes(bytes(msg))
    logger.info("SMTP не настроен, письмо сохранено: %s", path)
    return SendResult(False, f"SMTP бапталмаған: хат {path.name} файлына сақталды (демо-режим)", path)


__all__ = ["EmailError", "SendResult", "build_message", "formataddr", "is_configured", "send_email"]
