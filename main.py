import asyncio
import os
import time

from aiogram import Bot, Dispatcher, F, types
from aiogram.enums import ChatType
from aiogram.types import ReplyKeyboardRemove
from dotenv import load_dotenv

from actions import handle, SupportRequest
import controls as ui
from catalog import pages
from storage import Sheets, initial

load_dotenv()
bot = Bot(os.environ['BOT_TOKEN'])
dp = Dispatcher()
owner = os.getenv('OWNER_ID', '').strip()
url = os.getenv('SHEETS_URL', '').strip()
key = os.getenv('SHEETS_KEY', '').strip()
configured = bool(owner or url or key)
if configured and (not owner.isascii() or not owner.isdecimal() or owner.startswith('0')):
    raise ValueError('Set OWNER_ID to the numeric Telegram user ID')
store = Sheets(url, key) if configured else None
dialogs = {}
support_sent = {}
lock = asyncio.Lock()


@dp.message(F.chat.type == ChatType.PRIVATE, F.text | F.users_shared | F.forward_origin)
async def reply(message: types.Message):
    user = message.from_user
    if not user or user.is_bot or message.chat.id != user.id:
        return
    uid = str(user.id)
    text = '' if message.forward_origin else (message.text or '').strip()
    if text == '/id':
        await message.answer(f'Ваш Telegram ID — {uid}')
        return
    async with lock:
        for stale in [k for k,v in dialogs.items() if v['expires'] <= time.time()]:
            del dialogs[stale]
        if store:
            username = (await bot.me()).username
            def action(state):
                return handle(state, uid, owner, text, user.full_name, username, dialogs.get(uid),
                              shared=message.users_shared, forwarded=message.forward_origin)
            try:
                result = await store.apply(uid, message.message_id, action)
            except Exception:
                # Do not log request details, private URLs or credentials.
                print('Google Sheets unavailable. Check deployment and settings.')
                await message.answer('Не удалось проверить доступ. Повторите запрос позже.')
                return
            if result is None:
                return
        else:
            # Keep existing search until the first activation. No writes or admin privileges.
            db = initial()
            db['staff'][uid] = dict(role='waiter', venue='1')
            result = handle(db, uid, '', text, '', '', dialogs.get(uid))
        answer, keyboard, next_step = result
        if isinstance(answer, SupportRequest):
            now = time.time()
            for stale in [k for k,v in support_sent.items() if now - v >= 60]:
                del support_sent[stale]
            if uid in support_sent:
                answer = 'Подождите минуту между обращениями. Затем отправьте сообщение снова.'
                keyboard = ui.keyboard([[ui.CANCEL]])
            else:
                role = {'owner': 'Владелец', 'admin': 'Администратор', 'waiter': 'Официант'}[answer.role]
                contact = f' (@{user.username})' if user.username else ''
                notification = (f'💬 Новое обращение в поддержку\n'
                                f'Ресторан: {answer.venue}\n'
                                f'От: {user.full_name}{contact}\n'
                                f'Роль: {role}\nTelegram ID: {uid}\n\n'
                                f'{answer.text}')
                try:
                    await bot.send_message(int(owner), notification, disable_web_page_preview=True)
                except Exception:
                    print('Support delivery failed.')
                    answer = 'Не удалось отправить сообщение. Попробуйте ещё раз или нажмите «Отмена».'
                    keyboard = ui.keyboard([[ui.CANCEL]])
                else:
                    support_sent[uid] = now
                    answer = '✅ Сообщение отправлено в поддержку.'
                    next_step = None
        if next_step:
            dialogs[uid] = next_step
        else:
            dialogs.pop(uid, None)
        for part in pages(answer.splitlines()):
            await message.answer(part, reply_markup=keyboard or ReplyKeyboardRemove(),
                                 disable_web_page_preview=True)


if __name__ == '__main__':
    asyncio.run(dp.start_polling(bot))
