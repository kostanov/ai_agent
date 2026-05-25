"""Инструменты бота: поиск, HTTP, файлы, терминал, погода, крипта."""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any

import httpx
from ddgs import DDGS
from langchain_core.tools import tool

BOT_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = BOT_DIR / "workspace"

BLOCKED_TERMINAL_PATTERNS = (
    r"\brm\s+-rf\b",
    r"\bsudo\b",
    r"\bmkfs\b",
    r"\bdd\s+if=",
    r">\s*/dev/",
    r"\bchmod\s+777\b",
    r"\|\s*bash\b",
    r"\|\s*sh\b",
    r"&&\s*rm\b",
)


def ensure_workspace() -> None:
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)


def _resolve_path(path: str) -> Path:
    ensure_workspace()
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = WORKSPACE_ROOT / candidate
    resolved = candidate.resolve()
    if not str(resolved).startswith(str(WORKSPACE_ROOT.resolve())):
        msg = f"Доступ к пути вне рабочей директории бота запрещён: {path}"
        raise ValueError(msg)
    return resolved


@tool
def web_search(query: str, max_results: int = 5) -> str:
    """Искать актуальную информацию в интернете через DuckDuckGo."""
    results: list[dict[str, str]] = []
    with DDGS() as ddgs:
        for item in ddgs.text(query, max_results=max_results):
            results.append(
                {
                    "title": item.get("title", ""),
                    "href": item.get("href", ""),
                    "body": item.get("body", ""),
                }
            )
    if not results:
        return "По запросу ничего не найдено."
    return json.dumps(results, ensure_ascii=False, indent=2)


@tool
def http_request(
    method: str,
    url: str,
    headers: str | None = None,
    body: str | None = None,
    timeout: int = 30,
) -> str:
    """Выполнить HTTP-запрос (GET, POST, PUT, PATCH, DELETE) через httpx."""
    allowed_methods = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}
    method_upper = method.upper()
    if method_upper not in allowed_methods:
        return f"Метод {method} не поддерживается."

    parsed_headers: dict[str, str] = {}
    if headers:
        parsed_headers = json.loads(headers)

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        response = client.request(
            method_upper,
            url,
            headers=parsed_headers or None,
            content=body.encode() if body else None,
        )

    preview = response.text[:4000]
    if len(response.text) > 4000:
        preview += "\n...[обрезано]"

    payload = {
        "status_code": response.status_code,
        "headers": dict(response.headers),
        "body": preview,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


@tool
def read_file(path: str) -> str:
    """Прочитать файл из bot/workspace: txt, md, pdf, docx. Возвращает извлечённый текст."""
    from bot.file_reader import extract_text

    file_path = _resolve_path(path)
    if not file_path.is_file():
        return f"Файл не найден: {file_path}"
    try:
        return extract_text(file_path)
    except ValueError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001
        return f"Ошибка чтения файла: {exc}"


@tool
def write_file(path: str, content: str) -> str:
    """Записать ПОЛНЫЙ текст в файл внутри bot/workspace. Файл будет отправлен пользователю в Telegram."""
    file_path = _resolve_path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")
    return f"Файл сохранён: {file_path}"


@tool
def run_terminal_command(command: str, timeout: int = 30) -> str:
    """Безопасно выполнить терминальную команду в рабочей директории бота."""
    command_lower = command.lower()
    for pattern in BLOCKED_TERMINAL_PATTERNS:
        if re.search(pattern, command_lower):
            return f"Команда отклонена по соображениям безопасности: {command}"

    try:
        args = shlex.split(command)
    except ValueError as exc:
        return f"Ошибка разбора команды: {exc}"

    if not args:
        return "Пустая команда."

    ensure_workspace()
    try:
        completed = subprocess.run(
            args,
            cwd=WORKSPACE_ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"Команда превысила лимит времени ({timeout} с)."

    output = {
        "returncode": completed.returncode,
        "stdout": completed.stdout[-4000:],
        "stderr": completed.stderr[-2000:],
    }
    return json.dumps(output, ensure_ascii=False, indent=2)


@tool
def get_weather(city: str) -> str:
    """Получить текущую погоду для города (температура, ветер, условия)."""
    with httpx.Client(timeout=20.0) as client:
        geo_response = client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "ru", "format": "json"},
        )
        geo_response.raise_for_status()
        geo_data = geo_response.json()

    results = geo_data.get("results") or []
    if not results:
        return f"Город '{city}' не найден."

    place = results[0]
    latitude = place["latitude"]
    longitude = place["longitude"]
    location_name = place.get("name", city)
    country = place.get("country", "")

    with httpx.Client(timeout=20.0) as client:
        weather_response = client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current_weather": "true",
            },
        )
        weather_response.raise_for_status()
        weather_data = weather_response.json()

    current: dict[str, Any] = weather_data.get("current_weather", {})
    payload = {
        "city": location_name,
        "country": country,
        "latitude": latitude,
        "longitude": longitude,
        "temperature_c": current.get("temperature"),
        "windspeed_kmh": current.get("windspeed"),
        "winddirection": current.get("winddirection"),
        "weathercode": current.get("weathercode"),
        "time": current.get("time"),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


@tool
def get_crypto_price(coin: str, currency: str = "usd") -> str:
    """Узнать текущую цену криптовалюты (bitcoin, ethereum и т.д.) в заданной валюте."""
    coin_id = coin.strip().lower()
    currency_code = currency.strip().lower()

    with httpx.Client(timeout=20.0) as client:
        response = client.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": coin_id, "vs_currencies": currency_code},
        )
        response.raise_for_status()
        data = response.json()

    if coin_id not in data:
        return f"Криптовалюта '{coin}' не найдена. Используй id CoinGecko, например: bitcoin."

    price = data[coin_id].get(currency_code)
    if price is None:
        return f"Валюта '{currency}' не поддерживается для {coin_id}."

    result = {"coin": coin_id, "currency": currency_code, "price": float(price)}
    return json.dumps(result, ensure_ascii=False, indent=2)


def get_core_tools() -> list:
    return [
        web_search,
        http_request,
        read_file,
        write_file,
        run_terminal_command,
        get_weather,
        get_crypto_price,
    ]
