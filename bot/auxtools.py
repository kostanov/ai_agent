"""Дополнительные инструменты бота: курсы ЦБ РФ и QR-коды."""

from __future__ import annotations

import json
from datetime import date

import qrcode
from cbrapi.currency import get_time_series
from langchain_core.tools import tool

from bot.tools import _resolve_path, ensure_workspace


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
    """Создать QR-код из текста и сохранить PNG в рабочей директории бота."""
    if not text.strip():
        return "Текст для QR-кода не может быть пустым."

    ensure_workspace()
    output_path = _resolve_path(filename)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    image = qrcode.make(text)
    image.save(output_path)

    return f"QR-код сохранён: {output_path}\nТекст QR: {text.strip()}"


def get_aux_tools() -> list:
    return [get_fiat_exchange_rates, generate_qr_code]
