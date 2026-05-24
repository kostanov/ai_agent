#!/usr/bin/env python3
"""Запуск Telegram-бота."""

from __future__ import annotations

import sys

import telebot
from telebot.apihelper import ApiException

from bot.assistant import build_assistant
from bot.config import configure_telegram_api, get_bot_token, load_env
from bot.delivery import register_handlers


def _verify_bot_connection(bot: telebot.TeleBot, api_url: str | None) -> None:
    try:
        me = bot.get_me()
    except ApiException as exc:
        hint = (
            "Проверьте BOT_TOKEN и адреса эмулятора в bot/.env.\n"
            "Для локального Bot API нужен полный шаблон, например:\n"
            "  BOT_BASE_URL=http://127.0.0.1:8081/bot{0}/{1}\n"
            "  BOT_BASE_FILE_URL=http://127.0.0.1:8081/file/bot{0}/{1}\n"
            "Можно указать только хост — путь /bot{0}/{1} добавится автоматически."
        )
        if api_url:
            hint = f"Текущий BOT_BASE_URL: {api_url}\n\n" + hint
        raise RuntimeError(
            f"Не удалось подключиться к Telegram API: {exc}\n\n{hint}"
        ) from exc

    username = me.username or me.first_name
    print(f"Подключено: @{username} (id={me.id})")


def main() -> int:
    load_env()
    api_url, _files_url = configure_telegram_api()

    try:
        token = get_bot_token()
        assistant = build_assistant()
    except RuntimeError as exc:
        print(f"Ошибка конфигурации: {exc}")
        print("Создайте bot/.env на основе bot/.env.example")
        return 1

    bot = telebot.TeleBot(token, parse_mode=None)

    try:
        _verify_bot_connection(bot, api_url)
    except RuntimeError as exc:
        print(exc)
        return 1

    register_handlers(bot, assistant)

    print("Telegram-бот запущен. Ожидание сообщений...")
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
