# Список команд по умолчанию
default:
    @just --list

# Запуск CLI-агента
run:
    uv run python -m agent.run

# Запуск Telegram-бота
bot:
    uv run python -m bot.run

# Линтинг
lint:
    uv run ruff check .

# Линтинг с автоисправлением
fix:
    uv run ruff check --fix .

# Форматирование
format:
    uv run ruff format .
