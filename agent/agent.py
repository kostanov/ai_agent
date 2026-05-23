"""Логика AI-агента на LangChain + OpenAI."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage
from langchain_openai import ChatOpenAI

from agent.auxtools import get_aux_tools
from agent.tools import get_core_tools

AGENT_DIR = Path(__file__).resolve().parent
MEMORY_PATH = AGENT_DIR / "memory.json"
ENV_PATH = AGENT_DIR / ".env"

SYSTEM_PROMPT = """Ты локальный AI-агент в терминале. Понимаешь задачи на естественном языке,
сам выбираешь подходящий инструмент и даёшь структурированный ответ на русском языке.

Доступные инструменты:
- web_search — актуальная информация из интернета
- http_request — произвольные HTTP-запросы
- read_file / write_file — работа с файлами проекта
- run_terminal_command — безопасные shell-команды в проекте
- get_weather — погода по городу
- get_crypto_price — цена криптовалюты
- get_fiat_exchange_rates — курсы EUR и RUB за 1 USD (ЦБ РФ)
- generate_qr_code — QR-код из текста

Если данных недостаточно — задай уточняющий вопрос.
Не выдумывай факты: для погоды, курсов и поиска используй инструменты."""


def load_env() -> None:
    load_dotenv(ENV_PATH)
    load_dotenv(AGENT_DIR.parent / ".env")


def _empty_memory() -> dict[str, Any]:
    return {"history": [], "summary": ""}


def load_memory() -> dict[str, Any]:
    if not MEMORY_PATH.exists():
        return _empty_memory()
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return _empty_memory()
    if not isinstance(data, dict):
        return _empty_memory()
    data.setdefault("history", [])
    data.setdefault("summary", "")
    return data


def save_memory(data: dict[str, Any]) -> None:
    MEMORY_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def append_memory_turn(user_text: str, assistant_text: str) -> None:
    memory = load_memory()
    memory["history"].append(
        {
            "timestamp": datetime.now(UTC).isoformat(),
            "user": user_text,
            "assistant": assistant_text,
        }
    )
    memory["history"] = memory["history"][-50:]
    memory["summary"] = _build_summary(memory["history"])
    save_memory(memory)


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


def memory_context() -> str:
    memory = load_memory()
    parts: list[str] = []
    if memory.get("summary"):
        parts.append("Краткая память прошлых диалогов:\n" + memory["summary"])
    return "\n\n".join(parts)


def create_llm() -> ChatOpenAI:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        msg = "OPENAI_API_KEY не задан. Добавьте ключ в agent/.env"
        raise RuntimeError(msg)

    kwargs: dict[str, Any] = {
        "model": "gpt-4o-mini",
        "temperature": 0,
        "api_key": api_key,
    }
    api_url = os.getenv("OPENAI_API_URL")
    if api_url:
        kwargs["base_url"] = api_url
    return ChatOpenAI(**kwargs)


def build_agent():
    llm = create_llm()
    tools = get_core_tools() + get_aux_tools()
    return create_agent(llm, tools=tools, system_prompt=SYSTEM_PROMPT)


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
    return "Не удалось получить ответ от агента."


def ask_agent(agent, user_text: str) -> str:
    context = memory_context()
    prompt = user_text
    if context:
        prompt = f"{context}\n\nТекущий запрос:\n{user_text}"

    result = agent.invoke(
        {"messages": [HumanMessage(content=prompt)]},
    )
    messages = result.get("messages", [])
    reply = _extract_reply(messages)
    append_memory_turn(user_text, reply)
    return reply
