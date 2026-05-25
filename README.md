# AI Agent

Локальный AI-агент на базе OpenAI (LangChain) с терминальным интерфейсом и Telegram-ботом. Агент понимает задачи на естественном языке, сам выбирает инструменты и сохраняет контекст диалога.

## Возможности

### Инструменты агента

| Инструмент | Описание |
|------------|----------|
| **Web Search** | Поиск в интернете через DuckDuckGo |
| **HTTP API** | Запросы к внешним API через `httpx` |
| **Файлы** | Чтение и запись в рабочей директории |
| **Терминал** | Безопасное выполнение shell-команд (ограниченный whitelist) |
| **Память** | История диалога в `memory.json` |
| **Погода** | Open-Meteo + geocoding по названию города |
| **Криптовалюты** | Курсы через CoinGecko API |
| **Валюты ЦБ РФ** | EUR и RUB за 1 USD (`cbrapi`) |
| **QR-код** | Генерация PNG (`qrcode`) |

### CLI-агент (`agent/`)

- Интерактивный чат в терминале
- Память в `agent/memory.json`

### Telegram-бот (`bot/`)

- Автономный пакет, **не зависит** от `agent/`
- Поддержка локального эмулятора Bot API (`BOT_BASE_URL`, `BOT_BASE_FILE_URL`)
- Отправка созданных файлов и QR-кодов в чат
- **Приём файлов** от пользователя: txt, md, pdf, docx
- После загрузки файла бот уточняет задачу (суммаризация, перевод и т.д.)
- Команда `/cancel` — отменить ожидание файла

## Структура проекта

```
ai_agent/
├── agent/                 # CLI-агент
│   ├── agent.py           # LangChain + OpenAI
│   ├── tools.py           # основные инструменты
│   ├── auxtools.py        # курсы ЦБ, QR
│   ├── run.py             # точка входа CLI
│   ├── memory.json        # память диалога
│   └── .env.example
├── bot/                   # Telegram-бот
│   ├── assistant.py       # агент и память по chat_id
│   ├── tools.py           # инструменты (workspace бота)
│   ├── auxtools.py
│   ├── file_reader.py     # txt, md, pdf, docx
│   ├── uploads.py         # приём файлов из Telegram
│   ├── delivery.py        # handlers, отправка вложений
│   ├── config.py          # токен, URL эмулятора
│   ├── run.py
│   ├── workspace/         # файлы бота
│   └── .env.example
├── screenshots/           # скриншоты работы бота
├── justfile
├── pyproject.toml
└── README.md
```

## Требования

- Python **3.14+**
- [uv](https://docs.astral.sh/uv/) — управление зависимостями
- [just](https://github.com/casey/just) — команды проекта (опционально)
- Ключ **OpenAI API** (или совместимый прокси)
- Для бота: токен Telegram от [@BotFather](https://t.me/BotFather) или локальный эмулятор

## Установка

```bash
git clone <url-репозитория>
cd ai_agent

uv sync
```

Зависимости устанавливаются из `pyproject.toml` (LangChain, OpenAI, telebot, httpx, ddgs, cbrapi, qrcode, pypdf, python-docx и др.).

## Настройка

### CLI-агент

```bash
cp agent/.env.example agent/.env
```

Заполните в `agent/.env`:

```env
OPENAI_API_KEY=ваш-ключ
OPENAI_API_URL=https://api.openai.com/v1   # опционально, для прокси
```

### Telegram-бот

```bash
cp bot/.env.example bot/.env
```

Заполните в `bot/.env`:

```env
BOT_TOKEN=токен-от-BotFather
OPENAI_API_KEY=ваш-ключ
OPENAI_API_URL=https://api.openai.com/v1   # опционально
OPENAI_MODEL=gpt-4o-mini                   # опционально
```

#### Локальный эмулятор Telegram

Если используете [telegram-bot-api](https://github.com/tdlib/telegram-bot-api) или другой эмулятор, укажите адрес (путь `/bot{0}/{1}` добавится автоматически):

```env
BOT_BASE_URL=http://127.0.0.1:8081
BOT_BASE_FILE_URL=http://127.0.0.1:8081
```

Для обычного Telegram эти переменные **не задавайте**.

## Запуск

Список команд:

```bash
just
# или: just --list
```

| Команда | Действие |
|---------|----------|
| `just run` | CLI-агент в терминале |
| `just bot` | Telegram-бот |
| `just lint` | Проверка кода (ruff) |
| `just fix` | Автоисправление линтера |
| `just format` | Форматирование (ruff) |

### CLI

```bash
just run
```

Примеры запросов: «Какая погода в Москве?», «Сколько стоит bitcoin?», «Какой курс рубля?». Выход: `exit`, `quit`, `выход`.

### Telegram-бот

```bash
just bot
```

При успешном старте в консоли: `Подключено: @username`.

**Примеры в чате:**

- «Какая погода в Санкт-Петербурге?»
- «Сколько стоит ethereum в usd?»
- «Какой курс рубля?»
- «Создай QR-код для текста: https://example.com»
- Отправьте файл `.md` / `.pdf` — бот спросит, что сделать, затем напишите: «кратко перескажи»

## Скриншоты сеанса работы

Демонстрация работы Telegram-бота (папка `screenshots/`).

### Начало диалога и справка

![Старт бота](screenshots/chat-01.png)

![Диалог — примеры запросов](screenshots/chat-02.png)

![Продолжение диалога](screenshots/chat-03.png)

### Погода, курсы, поиск

![Запрос погоды](screenshots/chat-04.png)

![Ответ о погоде](screenshots/chat-05.png)

![Курсы и справочные запросы](screenshots/chat-06.png)

![Криптовалюты / валюты](screenshots/chat-07.png)

![Результаты инструментов](screenshots/chat-08.png)

### QR-код и файлы

![Генерация QR-кода](screenshots/chat-09.png)

![QR-код в чате](screenshots/chat-10.png)

![Создание и отправка файла](screenshots/chat-11.png)

![Экспорт ответа в файл](screenshots/chat-12.png)

### Загрузка файлов пользователем

![Отправка файла боту](screenshots/chat-13.png)

![Уточнение задачи по файлу](screenshots/chat-14.png)

![Обработка документа (суммаризация / перевод)](screenshots/chat-15.png)

![Итог обработки файла](screenshots/chat-16.png)

## Технологии

- **Python 3.14**, **uv**
- **OpenAI** (`gpt-4o-mini` по умолчанию) через `langchain-openai`
- **LangChain** — агентная логика и инструменты
- **pyTelegramBotAPI** (`telebot`) — Telegram
- **DuckDuckGo** (`ddgs`), **httpx**, **cbrapi**, **qrcode**, **pypdf**, **python-docx**

## Лицензия

Учебный проект (домашнее задание). См. `homework.md`.
