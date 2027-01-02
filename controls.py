"""Private chat controls. Every action must also be authorized by the handler."""
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, KeyboardButtonRequestUsers

SEARCH, MENU, SUPPORT = '🔍 Поиск блюда', '📋 Меню', '💬 Поддержка'
HELP = SUPPORT  # compatibility with older callers
ADD, EDIT, DELETE = '➕ Добавить блюдо', '✏️ Редактировать блюдо', '🗑 Удалить блюдо'
STAFF, INVITE, REVOKE = '👥 Сотрудники', '🔗 Пригласить официанта', '🚫 Отозвать доступ'
APPOINT, VENUES, CREATE = '🔢 Назначить по ID', '🏠 Рестораны', '➕ Новый ресторан'
CANCEL, SAVE, CONFIRM = 'Отмена', 'Сохранить', 'Подтвердить удаление'
ADMIN = '⚙️ Админ-панель'
IMPORT = '📥 Импорт меню'
IMPORT_SAVE = '✅ Импортировать все'
IMPORT_TEMPLATE = '📄 Шаблоны Excel и Word'
PICK = "👤 Выбрать официантов"
GRANT = "✅ Добавить официантов"
MANAGE = (PICK, ADD, EDIT, DELETE, STAFF, INVITE, REVOKE, IMPORT)
ONE = '👤 Один контакт'
MANY = '👥 До 10 контактов'
PICK_ADMINS = '👑 Выбрать администраторов'
GRANT_ADMINS = '✅ Назначить администраторами'
LINK_ADMIN = '🔗 Личная ссылка на 24 часа'
OWNER_ONLY = (PICK_ADMINS, APPOINT, VENUES, CREATE)


def keyboard(rows):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=item) for item in row]
                                        for row in rows], resize_keyboard=True)


def home(role):
    rows = [[MENU, CATEGORIES], [SUPPORT]]
    if role in ('owner', 'admin'):
        rows.append([ADMIN])
    return keyboard(rows)


def admin_panel(role, request_id=1):
    if role not in ('owner', 'admin'):
        return home(role)
    rows = [[ADD, EDIT], [DELETE, STAFF], [INVITE, REVOKE], [IMPORT]]
    if role == 'owner':
        rows.extend([[PICK_ADMINS], [APPOINT], [VENUES, CREATE]])
    rows.append([HOME])
    panel = keyboard(rows)
    panel.keyboard.insert(2, [picker(PICK, request_id, 10)])
    return panel


def picker(label, rid, quantity):
    return KeyboardButton(text=label, request_users=KeyboardButtonRequestUsers(
        request_id=rid, user_is_bot=False, max_quantity=quantity,
        request_name=True, request_username=True,
    ))


def promotion_keyboard(rid, labels):
    board = keyboard([[label] for label in labels] + [[APPOINT, CANCEL]])
    board.keyboard.insert(0, [picker(ONE, rid, 1), picker(MANY, rid+1, 10)])
    return board


CATEGORIES, NEXT, PREV, BACK = '🗂 Категории', 'Далее ➡️', '⬅️ Назад', '↩️ К списку'
HOME = '🏠 Главное меню'


def pairs(items):
    return [items[i:i+2] for i in range(0, len(items), 2)]

