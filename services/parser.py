"""
Простой модуль мониторинга стиральных машин Unimetriq для Telegram бота
"""

import requests
from bs4 import BeautifulSoup
from typing import List, Dict, Optional
import re


class UnimetriqMonitor:
    """Монитор статусов стиральных и сушильных машин"""

    def __init__(self, client_id: str = "b56d061dabed69baa9b52aef98304fbf"):
        self.client_id = client_id
        self.url = f"https://cabinet.unimetriq.com/client/{client_id}"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })

    def get_machines(self) -> List[Dict]:
        """
        Получить список всех машин с их статусами

        Returns:
            List[Dict]: Список машин с полями:
                - number: номер машины (str)
                - type: тип (washer/dryer/capsule)
                - type_label: название на русском
                - status: статус (available/busy/disabled)
                - status_text: статус на русском
                - price: цена (int)
        """
        try:
            response = self.session.get(self.url, timeout=10)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, 'html.parser')
            machines = []

            for item in soup.find_all('div', class_='childItem'):
                machine = self._parse_machine(item)
                if machine:
                    machines.append(machine)

            return machines

        except Exception as e:
            print(f"Ошибка получения данных: {e}")
            return []

    def _parse_machine(self, item) -> Optional[Dict]:
        """Парсинг одной машины из HTML"""
        try:
            inner = item.find('div', class_=lambda x: x and 'border-' in x)
            if not inner:
                return None

            # Определяем статус по цвету
            status_map = {
                'border-success': ('available', 'Свободно'),
                'border-danger': ('busy', 'Занято'),
                'border-secondary': ('disabled', 'Отключено')
            }

            status, status_text = 'unknown', 'Неизвестно'
            for class_name in inner.get('class', []):
                if class_name in status_map:
                    status, status_text = status_map[class_name]
                    break

            # Номер машины
            number_div = inner.find('div', class_='mx-auto')
            number = number_div.get_text(strip=True) if number_div else ''

            # Тип машины
            type_label = inner.get('title', '')
            type_map = {
                'СТИРКА': 'washer',
                'СУШКА': 'dryer',
                'КАПСУЛА': 'capsule'
            }
            machine_type = type_map.get(type_label, 'unknown')

            # Цена
            price_span = inner.find('span', class_='withTooltip')
            price = 0
            if price_span:
                match = re.search(r'(\d+)', price_span.get_text(strip=True))
                if match:
                    price = int(match.group(1))

            return {
                'number': number,
                'type': machine_type,
                'type_label': type_label,
                'status': status,
                'status_text': status_text,
                'price': price
            }
        except:
            return None

    def get_available(self, machine_type: Optional[str] = None) -> List[Dict]:
        """
        Получить только свободные машины

        Args:
            machine_type: 'washer' или 'dryer' или None (все)
        """
        machines = self.get_machines()
        available = [m for m in machines if m['status'] == 'available']

        if machine_type:
            available = [m for m in available if m['type'] == machine_type]

        return available

    def has_changes(self, old_machines: List[Dict], new_machines: List[Dict]) -> List[Dict]:
        """
        Сравнить два списка машин и найти изменения статусов

        Returns:
            List[Dict]: Машины с изменившимся статусом, с дополнительными полями:
                - old_status: предыдущий статус
                - old_status_text: предыдущий статус на русском
        """
        changes = []

        old_dict = {m['number']: m for m in old_machines}
        new_dict = {m['number']: m for m in new_machines}

        for number, new_machine in new_dict.items():
            if number in old_dict:
                old_machine = old_dict[number]
                if old_machine['status'] != new_machine['status']:
                    change = new_machine.copy()
                    change['old_status'] = old_machine['status']
                    change['old_status_text'] = old_machine['status_text']
                    changes.append(change)

        return changes


# ============================================================================
# TELEGRAM BOT
# ============================================================================

import asyncio
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from aiogram.fsm.storage.memory import MemoryStorage


# Конфигурация
BOT_TOKEN = "8452632808:AAHYc5RwcM_JoOs8QAysABuOVqpL3JHnm-w"
CHECK_INTERVAL = 15  # Проверять каждые 30 секунд

# Хранилище данных
subscribers = set()  # ID пользователей с активными подписками
machines_cache = {}  # Кэш состояния машин для каждого пользователя


def get_keyboard(is_subscribed: bool):
    """Создать клавиатуру с кнопками"""
    if is_subscribed:
        button = KeyboardButton(text="⏸ Остановить уведомления")
    else:
        button = KeyboardButton(text="▶️ Начать мониторинг")

    return ReplyKeyboardMarkup(keyboard=[[button]], resize_keyboard=True)


async def format_machine_message(machine: Dict, is_change: bool = False) -> str:
    """Форматировать сообщение о машине"""
    emoji_map = {
        'washer': '🧺',
        'dryer': '💨',
        'capsule': '💊'
    }

    status_emoji = {
        'available': '✅',
        'busy': '⛔️',
        'disabled': '⚪️'
    }

    emoji = emoji_map.get(machine['type'], '❓')
    status_icon = status_emoji.get(machine['status'], '❓')

    if is_change and 'old_status_text' in machine:
        old_icon = status_emoji.get(machine['old_status'], '❓')
        return (
            f"{emoji} <b>Машина №{machine['number']}</b> ({machine['type_label']})\n"
            f"Статус изменился: {old_icon} {machine['old_status_text']} → {status_icon} {machine['status_text']}\n"
            f"Цена: {machine['price']}₽"
        )
    else:
        return (
            f"{emoji} <b>#{machine['number']}</b> {machine['type_label']} "
            f"{status_icon} {machine['status_text']} ({machine['price']}₽)"
        )


async def format_summary(machines: List[Dict]) -> str:
    """Форматировать сводку по всем машинам"""
    available_washers = [m for m in machines if m['type'] == 'washer' and m['status'] == 'available']
    available_dryers = [m for m in machines if m['type'] == 'dryer' and m['status'] == 'available']

    text = "🏠 <b>Общежитие - Статус машин</b>\n\n"

    text += f"🧺 <b>Стиральные машины:</b>\n"
    washers = [m for m in machines if m['type'] == 'washer']
    for m in washers:
        text += await format_machine_message(m) + "\n"

    text += f"\n💨 <b>Сушильные машины:</b>\n"
    dryers = [m for m in machines if m['type'] == 'dryer']
    for m in dryers:
        text += await format_machine_message(m) + "\n"

    capsules = [m for m in machines if m['type'] == 'capsule']
    if capsules:
        text += f"\n💊 <b>Капсулы:</b>\n"
        for m in capsules:
            text += await format_machine_message(m) + "\n"

    text += f"\n📊 Доступно: 🧺 {len(available_washers)} | 💨 {len(available_dryers)}"

    return text


async def monitoring_task(bot: Bot):
    """Фоновая задача мониторинга изменений"""
    monitor = UnimetriqMonitor()

    while True:
        try:
            if subscribers:
                current_machines = monitor.get_machines()

                if current_machines:
                    for user_id in list(subscribers):
                        # Проверяем изменения для каждого пользователя
                        if user_id in machines_cache:
                            changes = monitor.has_changes(
                                machines_cache[user_id],
                                current_machines
                            )

                            # Отправляем уведомления об изменениях
                            if changes:
                                for change in changes:
                                    message = await format_machine_message(change, is_change=True)
                                    try:
                                        await bot.send_message(
                                            user_id,
                                            message,
                                            parse_mode="HTML"
                                        )
                                    except Exception as e:
                                        print(f"Ошибка отправки уведомления пользователю {user_id}: {e}")

                        # Обновляем кэш
                        machines_cache[user_id] = current_machines

        except Exception as e:
            print(f"Ошибка в monitoring_task: {e}")

        await asyncio.sleep(CHECK_INTERVAL)


async def main():
    """Главная функция бота"""
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

    # Запускаем фоновую задачу мониторинга
    asyncio.create_task(monitoring_task(bot))

    @dp.message(Command("start"))
    async def cmd_start(message: Message):
        """Команда /start"""
        is_subscribed = message.from_user.id in subscribers

        await message.answer(
            "👋 Привет! Я бот для мониторинга стиральных машин.\n\n"
            "Нажми кнопку ниже, чтобы начать получать уведомления "
            "об изменении статусов машин.",
            reply_markup=get_keyboard(is_subscribed)
        )

    @dp.message(F.text == "▶️ Начать мониторинг")
    async def start_monitoring(message: Message):
        """Начать мониторинг"""
        user_id = message.from_user.id
        subscribers.add(user_id)

        # Загружаем текущее состояние
        monitor = UnimetriqMonitor()
        machines = monitor.get_machines()

        if machines:
            machines_cache[user_id] = machines
            summary = await format_summary(machines)
            await message.answer(
                f"✅ Мониторинг запущен!\n\n{summary}",
                parse_mode="HTML",
                reply_markup=get_keyboard(True)
            )
        else:
            await message.answer(
                "❌ Не удалось загрузить данные о машинах. Попробуйте позже.",
                reply_markup=get_keyboard(False)
            )

    @dp.message(F.text == "⏸ Остановить уведомления")
    async def stop_monitoring(message: Message):
        """Остановить мониторинг"""
        user_id = message.from_user.id
        if user_id in subscribers:
            subscribers.remove(user_id)
        if user_id in machines_cache:
            del machines_cache[user_id]

        await message.answer(
            "⏸ Уведомления остановлены.\n\n"
            "Нажмите кнопку, когда захотите возобновить мониторинг.",
            reply_markup=get_keyboard(False)
        )

    @dp.message(Command("status"))
    async def cmd_status(message: Message):
        """Команда /status - показать текущий статус"""
        monitor = UnimetriqMonitor()
        machines = monitor.get_machines()

        if machines:
            summary = await format_summary(machines)
            await message.answer(summary, parse_mode="HTML")
        else:
            await message.answer("❌ Не удалось загрузить данные о машинах.")

    # Запускаем бота
    print("🤖 Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    # Для тестирования только монитора (без бота)
    print("Тестирование монитора...\n")

    monitor = UnimetriqMonitor()
    machines = monitor.get_machines()

    if machines:
        print(f"✅ Найдено машин: {len(machines)}\n")

        for machine in machines:
            icon = {'washer': '🧺', 'dryer': '💨', 'capsule': '💊'}.get(machine['type'], '❓')
            status_icon = {'available': '✅', 'busy': '⛔️', 'disabled': '⚪️'}.get(machine['status'], '❓')

            print(f"{icon} #{machine['number']} {machine['type_label']:10} "
                  f"{status_icon} {machine['status_text']:12} {machine['price']}₽")

        print(f"\n🧺 Доступно стиральных: {len([m for m in machines if m['type'] == 'washer' and m['status'] == 'available'])}")
        print(f"💨 Доступно сушильных: {len([m for m in machines if m['type'] == 'dryer' and m['status'] == 'available'])}")
    else:
        print("❌ Не удалось получить данные")

    # Для запуска бота раскомментируйте:
    asyncio.run(main())