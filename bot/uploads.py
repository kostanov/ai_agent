"""Приём файлов из Telegram и ожидание инструкции пользователя."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import telebot
import telebot.apihelper as apihelper
from telebot import types
from telebot.apihelper import ApiException

from bot.file_reader import SUPPORTED_EXTENSIONS
from bot.tools import WORKSPACE_ROOT, ensure_workspace

BOT_DIR = Path(__file__).resolve().parent
PENDING_PATH = BOT_DIR / "pending_uploads.json"
UPLOADS_DIR = WORKSPACE_ROOT / "uploads"
MAX_UPLOAD_BYTES = 15 * 1024 * 1024


@dataclass
class PendingUpload:
    chat_id: int
    relative_path: str
    filename: str
    size: int

    @property
    def absolute_path(self) -> Path:
        return (WORKSPACE_ROOT / self.relative_path).resolve()


def _load_all() -> dict[str, dict]:
    if not PENDING_PATH.exists():
        return {}
    try:
        data = json.loads(PENDING_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _save_all(data: dict[str, dict]) -> None:
    PENDING_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_pending(chat_id: int) -> PendingUpload | None:
    raw = _load_all().get(str(chat_id))
    if not raw:
        return None
    return PendingUpload(**raw)


def set_pending(upload: PendingUpload) -> None:
    data = _load_all()
    data[str(upload.chat_id)] = asdict(upload)
    _save_all(data)


def clear_pending(chat_id: int) -> PendingUpload | None:
    data = _load_all()
    raw = data.pop(str(chat_id), None)
    _save_all(data)
    if not raw:
        return None
    return PendingUpload(**raw)


def upload_dir(chat_id: int) -> Path:
    ensure_workspace()
    directory = UPLOADS_DIR / str(chat_id)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _safe_filename(name: str) -> str:
    cleaned = Path(name).name.replace("\x00", "")
    return cleaned or "upload.bin"


def _download_telegram_file(bot: telebot.TeleBot, file_id: str) -> bytes:
    """Скачивание через apihelper — совместимо с эмуляторами без file_unique_id."""
    file_meta = apihelper.get_file(bot.token, file_id)
    if not isinstance(file_meta, dict):
        msg = "Неожиданный ответ getFile"
        raise ValueError(msg)
    file_path = file_meta.get("file_path")
    if not file_path:
        msg = "getFile не вернул file_path"
        raise ValueError(msg)
    try:
        return apihelper.download_file(bot.token, file_path)
    except ApiException as exc:
        msg = f"Не удалось скачать файл: {exc}"
        raise ValueError(msg) from exc


def save_telegram_document(
    bot: telebot.TeleBot, message: types.Message
) -> PendingUpload:
    document = message.document
    if document is None:
        msg = "Сообщение не содержит документа"
        raise ValueError(msg)

    filename = _safe_filename(document.file_name or "upload.bin")
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        formats = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ValueError(f"Поддерживаются только: {formats}")

    if document.file_size and document.file_size > MAX_UPLOAD_BYTES:
        raise ValueError(
            f"Файл слишком большой (макс. {MAX_UPLOAD_BYTES // (1024 * 1024)} МБ)"
        )

    chat_id = message.chat.id
    dest = upload_dir(chat_id) / filename
    if dest.exists():
        stem = dest.stem
        unique = getattr(document, "file_unique_id", None) or document.file_id
        dest = upload_dir(chat_id) / f"{stem}_{unique}{suffix}"

    dest.write_bytes(_download_telegram_file(bot, document.file_id))

    relative = dest.relative_to(WORKSPACE_ROOT.resolve())
    upload = PendingUpload(
        chat_id=chat_id,
        relative_path=str(relative),
        filename=filename,
        size=dest.stat().st_size,
    )
    set_pending(upload)
    return upload


def build_file_task_prompt(pending: PendingUpload, user_instruction: str) -> str:
    return (
        f"Пользователь загрузил файл `{pending.filename}`.\n"
        f"Путь в workspace: `{pending.relative_path}`\n\n"
        f"Инструкция пользователя: {user_instruction}\n\n"
        "Сначала прочитай файл инструментом read_file (поддерживаются txt, md, pdf, docx), "
        "затем выполни инструкцию. Ответь на русском языке."
    )


def prompt_what_to_do(filename: str) -> str:
    return (
        f"📎 Файл `{filename}` сохранён.\n\n"
        "Что с ним сделать? Например:\n"
        "• кратко перескажи\n"
        "• переведи на английский\n"
        "• выдели основные тезисы\n"
        "• исправь орфографию\n\n"
        "Напишите задачу следующим сообщением.\n"
        "Отмена: /cancel"
    )
