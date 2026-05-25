"""Дополнительные инструменты: курсы валют ЦБ РФ и генерация QR-кодов."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import qrcode
from cbrapi.currency import get_time_series
from langchain_core.tools import tool

AGENT_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = AGENT_DIR.parent


def _latest_rate(symbol: str) -> float:
    from datetime import timedelta

    today = date.today()
    day_before_yesterday = today - timedelta(days=2)

    start_date = str(day_before_yesterday)
    end_date = str(today)

    series = get_time_series(symbol, start_date, end_date)
    if series.empty:
        msg = f"Нет данных по курсу {symbol} за период {start_date} - {end_date}"
        raise ValueError(msg)
    return float(series.iloc[-1])


@tool
def get_fiat_exchange_rates() -> str:
    """Показать курсы EUR и RUB за 1 USD по данным ЦБ РФ."""
    usd_rub = _latest_rate("USD")
    eur_rub = _latest_rate("EUR")
    eur_per_usd = usd_rub / eur_rub

    payload = {
        "source": "ЦБ РФ",
        "date": str(date.today()),
        "per_1_usd": {
            "rub": round(usd_rub, 4),
            "eur": round(eur_per_usd, 6),
        },
        "details": {
            "usd_rub_official": round(usd_rub, 4),
            "eur_rub_official": round(eur_rub, 4),
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


@tool
def generate_qr_code(text: str, filename: str = "qrcode.png") -> str:
    """Создать QR-код из текста и сохранить PNG в рабочей директории проекта."""
    if not text.strip():
        return "Текст для QR-кода не может быть пустым."

    output_path = Path(filename)
    if not output_path.is_absolute():
        output_path = WORKSPACE_ROOT / output_path
    output_path = output_path.resolve()

    if not str(output_path).startswith(str(WORKSPACE_ROOT.resolve())):
        return "Сохранение QR-кода разрешено только внутри проекта."

    output_path.parent.mkdir(parents=True, exist_ok=True)

    image = qrcode.make(text)
    image.save(output_path)

    return f"QR-код сохранён: {output_path}"


def get_aux_tools() -> list:
    """Список дополнительных инструментов."""
    return [get_fiat_exchange_rates, generate_qr_code]
