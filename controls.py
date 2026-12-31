"""Private chat controls. Every action must also be authorized by the handler."""
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, KeyboardButtonRequestUsers

SEARCH, MENU, HELP = '🔍 Поиск блюда', '📋 Меню', '❓ Помощь'
ADD, EDIT, DELETE = '➕ Добавить блюдо', '✏️ Редактировать блюдо', '🗑 Удалить блюдо'
STAFF, INVITE, REVOKE = '👥 Сотрудники', '🔗 Пригласить официанта', '🚫 Отозвать доступ'
APPOINT, VENUES, CREATE = '👑 Назначить администратора', '🏠 Рестораны', '➕ Новый ресторан'
CANCEL, SAVE, CONFIRM = 'Отмена', 'Сохранить', 'Подтвердить удаление'
ADMIN = '⚙️ Админ-панель'
PICK = "👤 Выбрать официантов"
GRANT = "✅ Добавить официантов"
MANAGE = (PICK, ADD, EDIT, DELETE, STAFF, INVITE, REVOKE)
OWNER_ONLY = (APPOINT, VENUES, CREATE)


def keyboard(rows):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=item) for item in row]
                                        for row in rows], resize_keyboard=True)


def home(role):
    rows = [[MENU, CATEGORIES], [HELP]]
    if role in ('owner', 'admin'):
        rows.append([ADMIN])
    return keyboard(rows)


def admin_panel(role, request_id=1):
    if role not in ('owner', 'admin'):
        return home(role)
    rows = [[ADD, EDIT], [DELETE, STAFF], [INVITE, REVOKE]]
    if role == 'owner':
        rows.extend([[APPOINT], [VENUES, CREATE]])
    rows.append([HOME])
    panel = keyboard(rows)
    panel.keyboard.insert(2, [KeyboardButton(
        text=PICK, request_users=KeyboardButtonRequestUsers(
            request_id=request_id, user_is_bot=False, max_quantity=10,
            request_name=True, request_username=True,
        )
    )])
    return panel


CATEGORIES, NEXT, PREV, BACK = '🗂 Категории', 'Далее ➡️', '⬅️ Назад', '↩️ К списку'
HOME = '🏠 Главное меню'


def pairs(items):
    return [items[i:i+2] for i in range(0, len(items), 2)]
