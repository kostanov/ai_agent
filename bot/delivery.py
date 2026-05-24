"""Обработка сообщений и доставка файлов в Telegram."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import telebot
from telebot import types
from telebot.apihelper import ApiException

from bot.assistant import ask_assistant

MAX_MESSAGE_LENGTH = 4096
TEXT_FILE_SUFFIXES = {
    ".md",
    ".txt",
    ".json",
    ".csv",
    ".xml",
    ".html",
    ".htm",
    ".py",
    ".yaml",
    ".yml",
    ".log",
}
_FAKE_LINK_PATTERN = re.compile(
    r"\[([^\]]+)\]\((?:sandbox|file):[^)]+\)|(?:sandbox|file):/\S+",
    re.IGNORECASE,
)


@dataclass
class DeliveryResult:
    api_sent: list[str] = field(default_factory=list)
    text_sent: list[str] = field(default_factory=list)
    qr_sent: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.api_sent or self.text_sent or self.qr_sent)

    @property
    def used_fallback(self) -> bool:
        return bool(self.text_sent or self.qr_sent)


def send_typing(bot: telebot.TeleBot, chat_id: int) -> None:
    try:
        bot.send_chat_action(chat_id, "typing")
    except ApiException:
        pass


def send_text(bot: telebot.TeleBot, chat_id: int, text: str) -> None:
    if not text:
        bot.send_message(chat_id, "Пустой ответ.")
        return
    for offset in range(0, len(text), MAX_MESSAGE_LENGTH):
        bot.send_message(chat_id, text[offset : offset + MAX_MESSAGE_LENGTH])


def _try_send_binary(
    bot: telebot.TeleBot, chat_id: int, path: Path, *, as_photo: bool
) -> bool:
    try:
        with path.open("rb") as file_handle:
            if as_photo:
                bot.send_photo(chat_id, file_handle, caption=path.name)
            else:
                bot.send_document(chat_id, file_handle, visible_file_name=path.name)
        return True
    except ApiException:
        return False


def _send_text_file(bot: telebot.TeleBot, chat_id: int, path: Path) -> bool:
    if path.suffix.lower() not in TEXT_FILE_SUFFIXES:
        return False
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return False
    header = f"📄 {path.name}\n\n"
    send_text(bot, chat_id, header + content)
    return True


def _send_qr_fallback(
    bot: telebot.TeleBot, chat_id: int, path: Path, qr_texts: dict[str, str]
) -> bool:
    qr_text = qr_texts.get(path.name)
    if not qr_text:
        return False
    send_text(
        bot,
        chat_id,
        f"🖼 QR-код `{path.name}` (эмулятор не отправляет изображения)\n\n"
        f"Текст в QR-коде:\n{qr_text}",
    )
    return True


def send_artifacts(
    bot: telebot.TeleBot,
    chat_id: int,
    images: list[Path],
    files: list[Path],
    qr_texts: dict[str, str],
) -> DeliveryResult:
    result = DeliveryResult()
    sent: set[Path] = set()

    for path in images + files:
        if path in sent or not path.is_file():
            continue
        sent.add(path)

        delivered = False
        if path in images:
            delivered = _try_send_binary(bot, chat_id, path, as_photo=True)
        if not delivered:
            delivered = _try_send_binary(bot, chat_id, path, as_photo=False)

        if delivered:
            result.api_sent.append(path.name)
            continue

        if path in images and _send_qr_fallback(bot, chat_id, path, qr_texts):
            result.qr_sent.append(path.name)
            continue

        if _send_text_file(bot, chat_id, path):
            result.text_sent.append(path.name)
            continue

        result.failed.append(path.name)

    return result


def format_reply(text: str, delivery: DeliveryResult) -> str:
    text = _FAKE_LINK_PATTERN.sub(r"\1", text).strip()

    if delivery.api_sent:
        names = ", ".join(delivery.api_sent)
        return text or f"Файл отправлен: {names}"

    if delivery.text_sent:
        names = ", ".join(delivery.text_sent)
        return text or f"Содержимое файла отправлено сообщением: {names}"

    if delivery.qr_sent:
        return (
            text
            or "Текст QR-кода отправлен сообщением (изображение недоступно в эмуляторе)."
        )

    if delivery.failed:
        return text or "Файл создан, но отправить в чат не удалось."

    return text or "Готово."


def register_handlers(bot: telebot.TeleBot, assistant) -> None:
    @bot.message_handler(commands=["start", "help"])
    def handle_start(message: types.Message) -> None:
        bot.reply_to(
            message,
            "Привет! Я AI-агент в Telegram.\n\n"
            "Примеры:\n"
            "• Какая погода в Москве?\n"
            "• Сколько стоит bitcoin?\n"
            "• Какой курс рубля?\n"
            "• Создай QR-код для текста: hello\n\n"
            "Файлы и QR-коды пришлю в чат (текстом, если эмулятор не поддерживает вложения).",
        )

    @bot.message_handler(content_types=["text"])
    def handle_text(message: types.Message) -> None:
        user_text = (message.text or "").strip()
        if not user_text:
            return

        send_typing(bot, message.chat.id)
        try:
            response = ask_assistant(assistant, message.chat.id, user_text)
        except Exception as exc:  # noqa: BLE001
            bot.reply_to(message, f"Ошибка: {exc}")
            return

        delivery = send_artifacts(
            bot,
            message.chat.id,
            response.images,
            response.files,
            response.qr_texts,
        )

        reply_text = format_reply(response.text, delivery)
        if delivery.failed:
            reply_text += (
                "\n\n⚠️ Эмулятор Telegram не поддерживает sendPhoto/sendDocument для: "
                + ", ".join(delivery.failed)
                + ".\nФайлы сохранены в bot/workspace/."
            )

        send_text(bot, message.chat.id, reply_text)
