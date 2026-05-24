"""Конфигурация Telegram-бота."""

from __future__ import annotations

import os

import telebot.apihelper as apihelper

from bot.assistant import load_env as load_bot_env


def load_env() -> None:
    load_bot_env()


def _normalize_api_url(url: str, *, file_api: bool = False) -> str:
    """Приводит URL эмулятора к формату pyTelegramBotAPI: .../bot{0}/{1}."""
    url = url.strip().rstrip("/")
    if "{0}" in url and "{1}" in url:
        return url

    if file_api:
        if "/file/bot" in url:
            return f"{url}/{{0}}/{{1}}" if not url.endswith("{1}") else url
        return f"{url}/file/bot{{0}}/{{1}}"

    if url.endswith("/bot"):
        return f"{url}{{0}}/{{1}}"
    return f"{url}/bot{{0}}/{{1}}"


def configure_telegram_api() -> tuple[str | None, str | None]:
    """Настраивает эндпоинты Bot API. Возвращает итоговые URL для логов."""
    base_url = os.getenv("BOT_BASE_URL", "").strip()
    file_url = os.getenv("BOT_BASE_FILE_URL", "").strip()

    api_url: str | None = None
    files_url: str | None = None

    if base_url:
        api_url = _normalize_api_url(base_url, file_api=False)
        apihelper.API_URL = api_url
    if file_url:
        files_url = _normalize_api_url(file_url, file_api=True)
        apihelper.FILE_URL = files_url

    return api_url, files_url


def get_bot_token() -> str:
    token = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        msg = "BOT_TOKEN не задан. Добавьте токен в bot/.env"
        raise RuntimeError(msg)
    return token
