"""LangChain-агент и память диалогов для Telegram-бота."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI

from bot.auxtools import get_aux_tools
from bot.tools import WORKSPACE_ROOT, ensure_workspace, get_core_tools

BOT_DIR = Path(__file__).resolve().parent
MEMORY_PATH = BOT_DIR / "memory.json"
ENV_PATH = BOT_DIR / ".env"

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

SYSTEM_PROMPT = """Ты AI-агент в Telegram. Понимаешь задачи на естественном языке,
сам выбираешь подходящий инструмент и даёшь структурированный ответ на русском языке.

Доступные инструменты:
- web_search — актуальная информация из интернета
- http_request — произвольные HTTP-запросы
- read_file / write_file — файлы в bot/workspace (read_file: txt, md, pdf, docx)
- run_terminal_command — безопасные shell-команды в bot/workspace
- get_weather — погода по городу
- get_crypto_price — цена криптовалюты
- get_fiat_exchange_rates — курсы EUR и RUB за 1 USD (ЦБ РФ)
- generate_qr_code — QR-код из текста (сохраняется как PNG)

Если данных недостаточно — задай уточняющий вопрос.
Не выдумывай факты: для погоды, курсов и поиска используй инструменты.

Файлы и QR-коды:
- После write_file или generate_qr_code бот САМ отправляет файл пользователю в чат.
- НИКОГДА не давай ссылки sandbox:, file: или вымышленные URL для скачивания.
- Если создал файл — кратко напиши «Файл отправлен в чат» и не дублируй содержимое.
- В write_file передавай ПОЛНЫЙ текст без сокращений.
- Для экспорта прошлого ответа возьми полный текст из блока «Последний ответ ассистента» в контексте.

Загруженные пользователем файлы:
- Сохраняются в bot/workspace/uploads/.
- Если в сообщении указана задача по файлу — сначала read_file, затем выполни задачу (суммаризация, перевод и т.д.).
- Не выдумывай содержимое файла — только после read_file."""


def load_env() -> None:
    load_dotenv(ENV_PATH)


def _empty_chat_memory() -> dict[str, Any]:
    return {"history": [], "summary": ""}


def load_memory() -> dict[str, Any]:
    if not MEMORY_PATH.exists():
        return {"chats": {}}
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"chats": {}}
    if not isinstance(data, dict):
        return {"chats": {}}
    data.setdefault("chats", {})
    return data


def save_memory(data: dict[str, Any]) -> None:
    MEMORY_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _build_summary(history: list[dict[str, str]], limit: int = 8) -> str:
    if not history:
        return ""
    lines: list[str] = []
    for item in history[-limit:]:
        user = item.get("user", "").strip().replace("\n", " ")
        assistant = item.get("assistant", "").strip().replace("\n", " ")
        if user:
            lines.append(f"Пользователь: {user[:200]}")
        if assistant:
            lines.append(f"Агент: {assistant[:200]}")
    return "\n".join(lines)


def append_memory_turn(chat_id: int, user_text: str, assistant_text: str) -> None:
    memory = load_memory()
    key = str(chat_id)
    chat = memory["chats"].setdefault(key, _empty_chat_memory())
    chat["history"].append(
        {
            "timestamp": datetime.now(UTC).isoformat(),
            "user": user_text,
            "assistant": assistant_text,
        }
    )
    chat["history"] = chat["history"][-50:]
    chat["summary"] = _build_summary(chat["history"])
    save_memory(memory)


def memory_context(chat_id: int) -> str:
    memory = load_memory()
    chat = memory["chats"].get(str(chat_id), _empty_chat_memory())
    history: list[dict[str, str]] = chat.get("history", [])
    parts: list[str] = []

    if history:
        last = history[-1]
        parts.append(
            "Последний ответ ассистента (полный текст, используй для экспорта в файл):\n"
            + last.get("assistant", "")
        )
        if len(history) > 1:
            summary = _build_summary(history[:-1])
            if summary:
                parts.append("Более ранний контекст (кратко):\n" + summary)

    return "\n\n".join(parts)


def create_llm() -> ChatOpenAI:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        msg = "OPENAI_API_KEY не задан. Добавьте ключ в bot/.env"
        raise RuntimeError(msg)

    kwargs: dict[str, Any] = {
        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        "temperature": 0,
        "api_key": api_key,
    }
    api_url = os.getenv("OPENAI_API_URL")
    if api_url:
        kwargs["base_url"] = api_url
    return ChatOpenAI(**kwargs)


def build_assistant():
    ensure_workspace()
    llm = create_llm()
    tools = get_core_tools() + get_aux_tools()
    return create_agent(llm, tools=tools, system_prompt=SYSTEM_PROMPT)


@dataclass
class AssistantResponse:
    text: str
    files: list[Path] = field(default_factory=list)
    images: list[Path] = field(default_factory=list)
    qr_texts: dict[str, str] = field(default_factory=dict)


def _extract_reply(messages: list[Any]) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage) and message.content:
            content = message.content
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                chunks = []
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text":
                        chunks.append(str(block.get("text", "")))
                    elif isinstance(block, str):
                        chunks.append(block)
                return "\n".join(chunk for chunk in chunks if chunk)
    return "Не удалось получить ответ."


def _tool_message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks: list[str] = []
        for block in content:
            if isinstance(block, str):
                chunks.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                chunks.append(str(block.get("text", "")))
        return "\n".join(chunks)
    return str(content)


def _register_artifact(
    path: Path, seen: set[Path], files: list[Path], images: list[Path]
) -> None:
    if not path.is_file() or path in seen:
        return
    seen.add(path)
    if path.suffix.lower() in IMAGE_SUFFIXES:
        images.append(path)
    else:
        files.append(path)


def _snapshot_workspace() -> dict[Path, float]:
    ensure_workspace()
    return {
        path: path.stat().st_mtime
        for path in WORKSPACE_ROOT.rglob("*")
        if path.is_file()
    }


def _new_workspace_files(before: dict[Path, float]) -> list[Path]:
    after = _snapshot_workspace()
    return [path for path, mtime in after.items() if before.get(path, 0) < mtime]


def _extract_qr_texts(messages: list[Any]) -> dict[str, str]:
    qr_texts: dict[str, str] = {}
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        text = _tool_message_text(message.content)
        if "текст qr:" not in text.lower():
            continue
        path: Path | None = None
        qr_text: str | None = None
        for line in text.splitlines():
            lowered = line.lower()
            if "сохранён:" in lowered or "saved:" in lowered:
                path = Path(line.split(":", 1)[-1].strip())
            elif lowered.startswith("текст qr:"):
                qr_text = line.split(":", 1)[-1].strip()
        if path and qr_text:
            qr_texts[path.name] = qr_text
    return qr_texts


def _extract_artifacts(
    messages: list[Any],
    workspace_before: dict[Path, float],
) -> tuple[list[Path], list[Path], dict[str, str]]:
    files: list[Path] = []
    images: list[Path] = []
    seen: set[Path] = set()

    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        for line in _tool_message_text(message.content).splitlines():
            lowered = line.lower()
            if "сохранён:" not in lowered and "saved:" not in lowered:
                continue
            path = Path(line.split(":", 1)[-1].strip())
            _register_artifact(path, seen, files, images)

    for path in _new_workspace_files(workspace_before):
        _register_artifact(path, seen, files, images)

    return files, images, _extract_qr_texts(messages)


def ask_assistant(assistant, chat_id: int, user_text: str) -> AssistantResponse:
    context = memory_context(chat_id)
    prompt = user_text
    if context:
        prompt = f"{context}\n\nТекущий запрос:\n{user_text}"

    workspace_before = _snapshot_workspace()
    result = assistant.invoke({"messages": [HumanMessage(content=prompt)]})
    messages = result.get("messages", [])
    reply = _extract_reply(messages)
    files, images, qr_texts = _extract_artifacts(messages, workspace_before)
    append_memory_turn(chat_id, user_text, reply)
    return AssistantResponse(text=reply, files=files, images=images, qr_texts=qr_texts)
