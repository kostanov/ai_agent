"""Обработка сообщений и доставка файлов в Telegram."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import telebot
from telebot import types
from telebot.apihelper import ApiException

from bot.assistant import ask_assistant
from bot.uploads import (
    build_file_task_prompt,
    clear_pending,
    get_pending,
    prompt_what_to_do,
    save_telegram_document,
)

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
# Строки только о доставке файла/QR — не слать отдельным сообщением
_BOILERPLATE_LINE = re.compile(
    r"^(?:"
    r"файл(?:\s+с\s+)?.*отправлен.*"
    r"|.*qr[\s-]*код.*отправлен.*"
    r"|.*отправлен\s+в\s+чат.*"
    r"|скачайте\s+вложение.*"
    r"|готово\.?"
    r")$",
    re.IGNORECASE,
)


def _is_boilerplate_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    return bool(_BOILERPLATE_LINE.match(stripped))


def _clean_reply_text(text: str) -> str:
    text = _FAKE_LINK_PATTERN.sub(r"\1", text).strip()
    lines = [line for line in text.splitlines() if not _is_boilerplate_line(line)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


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
    text = _clean_reply_text(text)

    # Бинарное вложение уже в чате — не дублируем «файл отправлен»
    if delivery.api_sent and not delivery.used_fallback:
        return text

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


def _reply_from_assistant(
    bot: telebot.TeleBot,
    chat_id: int,
    response,
) -> None:
    delivery = send_artifacts(
        bot,
        chat_id,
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
    if reply_text:
        send_text(bot, chat_id, reply_text)


def register_handlers(bot: telebot.TeleBot, assistant) -> None:
    @bot.message_handler(commands=["start", "help"])
    def handle_start(message: types.Message) -> None:
        bot.reply_to(
            message,
            "Привет! Я AI-агент в Telegram.\n\n"
            "Примеры:\n"
            "• Какая погода в Москве?\n"
            "• Сколько стоит bitcoin?\n"
            "• Создай QR-код для текста: hello\n\n"
            "📎 Отправьте файл (txt, md, pdf, docx) — спрошу, что с ним сделать.\n"
            "Затем напишите задачу: пересказ, перевод, тезисы и т.д.",
        )

    @bot.message_handler(commands=["cancel"])
    def handle_cancel(message: types.Message) -> None:
        removed = clear_pending(message.chat.id)
        if removed:
            bot.reply_to(message, f"Загрузка `{removed.filename}` отменена.")
        else:
            bot.reply_to(message, "Нет ожидающего файла.")

    @bot.message_handler(content_types=["document"])
    def handle_document(message: types.Message) -> None:
        caption = (message.caption or "").strip()
        try:
            pending = save_telegram_document(bot, message)
        except ValueError as exc:
            bot.reply_to(message, str(exc))
            return
        except (ApiException, ValueError) as exc:
            bot.reply_to(message, str(exc))
            return

        if caption:
            send_typing(bot, message.chat.id)
            try:
                prompt = build_file_task_prompt(pending, caption)
                response = ask_assistant(assistant, message.chat.id, prompt)
            except Exception as exc:  # noqa: BLE001
                bot.reply_to(message, f"Ошибка: {exc}")
                return
            clear_pending(message.chat.id)
            _reply_from_assistant(bot, message.chat.id, response)
            return

        bot.reply_to(message, prompt_what_to_do(pending.filename))

    @bot.message_handler(content_types=["text"])
    def handle_text(message: types.Message) -> None:
        user_text = (message.text or "").strip()
        if not user_text:
            return

        pending = get_pending(message.chat.id)
        send_typing(bot, message.chat.id)

        if pending:
            prompt = build_file_task_prompt(pending, user_text)
            try:
                response = ask_assistant(assistant, message.chat.id, prompt)
            except Exception as exc:  # noqa: BLE001
                bot.reply_to(message, f"Ошибка: {exc}")
                return
            clear_pending(message.chat.id)
            _reply_from_assistant(bot, message.chat.id, response)
            return

        try:
            response = ask_assistant(assistant, message.chat.id, user_text)
        except Exception as exc:  # noqa: BLE001
            bot.reply_to(message, f"Ошибка: {exc}")
            return

        _reply_from_assistant(bot, message.chat.id, response)
