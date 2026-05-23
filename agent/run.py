#!/usr/bin/env python3
"""CLI-интерфейс локального AI-агента."""

from __future__ import annotations

import sys

from colorama import Fore, Style, init as colorama_init

from agent.agent import ask_agent, build_agent, load_env


def main() -> int:
    colorama_init(autoreset=True)
    load_env()

    try:
        agent = build_agent()
    except RuntimeError as exc:
        print(f"{Fore.RED}Ошибка конфигурации: {exc}{Style.RESET_ALL}")
        print("Создайте файл agent/.env на основе agent/.env.example")
        return 1

    print(f"{Fore.CYAN}AI-агент запущен.{Style.RESET_ALL}")
    print("Примеры: «Какая погода в Москве?», «Сколько стоит bitcoin?», «Курс рубля»")
    print("Команды: exit, quit, выход — завершить работу\n")

    while True:
        try:
            user_input = input(f"{Fore.GREEN}Вы:{Style.RESET_ALL} ").strip()
        except EOFError, KeyboardInterrupt:
            print("\nДо встречи!")
            return 0

        if not user_input:
            continue

        if user_input.lower() in {"exit", "quit", "выход", "q"}:
            print("До встречи!")
            return 0

        try:
            answer = ask_agent(agent, user_input)
        except Exception as exc:  # noqa: BLE001 — показываем ошибку пользователю в CLI
            print(f"{Fore.RED}Ошибка: {exc}{Style.RESET_ALL}")
            continue

        print(f"\n{Fore.YELLOW}Агент:{Style.RESET_ALL} {answer}\n")


if __name__ == "__main__":
    sys.exit(main())
