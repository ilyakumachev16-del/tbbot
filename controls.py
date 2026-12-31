"""Private chat controls. Every action must also be authorized by the handler."""
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

SEARCH, MENU, HELP = '🔍 Поиск блюда', '📋 Меню', '❓ Помощь'
ADD, EDIT, DELETE = '➕ Добавить блюдо', '✏️ Редактировать блюдо', '🗑 Удалить блюдо'
STAFF, INVITE, REVOKE = '👥 Сотрудники', '🔗 Пригласить официанта', '🚫 Отозвать доступ'
APPOINT, VENUES, CREATE = '👑 Назначить администратора', '🏠 Рестораны', '➕ Новый ресторан'
CANCEL, SAVE, CONFIRM = 'Отмена', 'Сохранить', 'Подтвердить удаление'
ADMIN = '⚙️ Админ-панель'
MANAGE = (ADD, EDIT, DELETE, STAFF, INVITE, REVOKE)
OWNER_ONLY = (APPOINT, VENUES, CREATE)


def keyboard(rows):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=item) for item in row]
                                        for row in rows], resize_keyboard=True)


def home(role):
    rows = [[MENU, CATEGORIES], [HELP]]
    if role in ('owner', 'admin'):
        rows.append([ADMIN])
    return keyboard(rows)


def admin_panel(role):
    if role not in ('owner', 'admin'):
        return home(role)
    rows = [[ADD, EDIT], [DELETE, STAFF], [INVITE, REVOKE]]
    if role == 'owner':
        rows.extend([[APPOINT], [VENUES, CREATE]])
    rows.append([HOME])
    return keyboard(rows)


CATEGORIES, NEXT, PREV, BACK = '🗂 Категории', 'Далее ➡️', '⬅️ Назад', '↩️ К списку'
HOME = '🏠 Главное меню'


def pairs(items):
    return [items[i:i+2] for i in range(0, len(items), 2)]
