import asyncio
import os
import time
from io import BytesIO
from pathlib import PurePath

from aiogram import Bot, Dispatcher, F, types
from aiogram.enums import ChatType
from aiogram.types import ReplyKeyboardRemove, InlineKeyboardMarkup, InlineKeyboardButton, ForceReply, BufferedInputFile
from dotenv import load_dotenv

from actions import handle, SupportRequest, ImportTemplates, import_access
import controls as ui
from catalog import pages
from storage import Sheets, initial
import support
import menu_import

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
support_replies = {}
lock = asyncio.Lock()


async def resolve_reply(data):
    if not store:
        return None
    result = await store.request('read')
    state = initial() if result['version'] == 0 else result['state']
    return support.recipient(data, key, owner, state)


@dp.callback_query(F.data.startswith(support.PREFIX))
async def start_support_reply(query: types.CallbackQuery):
    msg = query.message
    if (str(query.from_user.id) != owner or not isinstance(msg, types.Message)
            or msg.chat.type != ChatType.PRIVATE or msg.chat.id != query.from_user.id
            or not msg.from_user or msg.from_user.id != bot.id):
        await query.answer('Ответ доступен только владельцу.', show_alert=True)
        return
    await query.answer()
    async with lock:
        try:
            target = await resolve_reply(query.data)
        except Exception:
            await msg.answer('Не удалось проверить доступ. Нажмите «Ответить» ещё раз.')
            return
        if not target:
            await msg.answer('Обращение устарело или доступ сотрудника изменился.')
            return
        uid, venue = target
        # The reply must refer to this exact prompt, not another user's ticket.
        prompt = await msg.reply(
            f'{support.PROMPT}\nРесторан: {venue}\nTelegram ID: {uid}\n\n'
            'Напишите ответ (до 2000 символов). Для отмены отправьте /cancel.',
            reply_markup=ForceReply(input_field_placeholder='Напишите ответ сотруднику'))
        dialogs.pop(owner, None)
        support_replies[owner] = dict(data=query.data, prompt=prompt.message_id,
                                      expires=time.time()+1200)


async def finish_support_reply(message, text, pending):
    if text in ('/cancel', ui.CANCEL, '/start', ui.HOME):
        support_replies.pop(owner, None)
        await message.answer('Ответ отменён.', reply_markup=ui.home('owner'))
        return
    if pending['expires'] <= time.time():
        support_replies.pop(owner, None)
        await message.answer('Время ответа истекло. Нажмите «Ответить» под обращением ещё раз.',
                             reply_markup=ui.home('owner'))
        return
    if not message.reply_to_message or message.reply_to_message.message_id != pending['prompt']:
        await message.answer('Ответьте именно на последнее сообщение с запросом ответа или отправьте /cancel.')
        return
    if not text or message.forward_origin or message.users_shared or text.startswith('/') or len(text) > 2000:
        await message.answer('Нужен обычный текст до 2000 символов. Ответьте на исходный запрос или отправьте /cancel.')
        return
    try:
        target = await resolve_reply(pending['data'])
    except Exception:
        await message.answer('Не удалось проверить доступ. Повторите ответ на исходный запрос позже.')
        return
    if not target:
        support_replies.pop(owner, None)
        await message.answer('Обращение устарело или доступ сотрудника изменился. Ответ не отправлен.',
                             reply_markup=ui.home('owner'))
        return
    try:
        await bot.send_message(int(target[0]), '💬 Ответ от поддержки\n\n' + text +
                               '\n\nЧтобы продолжить диалог, нажмите «💬 Поддержка».',
                               disable_web_page_preview=True)
    except Exception:
        await message.answer('Не удалось доставить ответ. Повторите его в ответ на исходный запрос или отправьте /cancel.')
        return
    support_replies.pop(owner, None)
    await message.answer('✅ Ответ отправлен сотруднику.', reply_markup=ui.home('owner'))


@dp.message(F.chat.type == ChatType.PRIVATE, F.document)
async def import_document(message: types.Message):
    user = message.from_user
    if not user or user.is_bot or message.chat.id != user.id:
        return
    uid = str(user.id)
    async with lock:
        if uid == owner and uid in support_replies:
            await message.answer('Для ответа поддержке нужен текст. Отправьте /cancel для отмены.')
            return
        if not store or not owner:
            await message.answer('Импорт меню недоступен.')
            return
        dialog = dialogs.get(uid)
        try:
            snapshot = await store.request('read')
            state = initial() if snapshot['version'] == 0 else snapshot['state']
            if not import_access(state, uid, owner, dialog):
                await message.answer('Для импорта владелец или администратор должен открыть «Импорт меню».')
                return
            doc = message.document
            filename = doc.file_name or ''
            parsed, error = None, None
            try:
                if PurePath(filename).suffix.lower() not in ('.xlsx', '.docx'):
                    raise menu_import.ImportErrorMessage('Пришлите файл .xlsx или .docx.')
                if doc.file_size is None or not 0 < doc.file_size <= menu_import.MAX_FILE:
                    raise menu_import.ImportErrorMessage('Размер файла должен быть известен и не более 2 МБ.')
                stream = BytesIO()
                await bot.download(doc, destination=stream, timeout=15)
                parsed = await asyncio.to_thread(menu_import.parse, filename, stream.getvalue())
            except menu_import.ImportErrorMessage as exc:
                error = str(exc)
            except Exception:
                error = 'Не удалось скачать файл. Попробуйте отправить его ещё раз.'
            def action(db):
                return handle(db, uid, owner, '', user.full_name, '', dialog,
                              document=True, imported=parsed, import_error=error)
            result = await store.apply(uid, message.message_id, action)
        except Exception:
            await message.answer('Не удалось проверить доступ или прочитать меню. Повторите запрос позже.')
            return
        if result is None:
            return
        answer, keyboard, next_step = result
        if next_step:
            dialogs[uid] = next_step
        else:
            dialogs.pop(uid, None)
        for part in pages(answer.splitlines()):
            await message.answer(part, reply_markup=keyboard or ReplyKeyboardRemove(),
                                 disable_web_page_preview=True)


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
        if uid == owner:
            pending = support_replies.get(uid)
            if pending:
                await finish_support_reply(message, text, pending)
                return
            previous = message.reply_to_message
            if (previous and previous.from_user and previous.from_user.id == bot.id
                    and (previous.text or '').startswith(support.PROMPT)):
                await message.answer('Нажмите «Ответить» под обращением ещё раз.', reply_markup=ui.home('owner'))
                return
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
        if isinstance(answer, ImportTemplates):
            try:
                for filename, data in await asyncio.to_thread(menu_import.templates):
                    await message.answer_document(BufferedInputFile(data, filename=filename))
                answer = answer.text
            except Exception:
                answer = 'Не удалось отправить шаблоны. Нажмите кнопку ещё раз.'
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
                    reply_button = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                        text='✉️ Ответить', callback_data=support.token(key, owner, uid, next_step['scope']))]])
                    await bot.send_message(int(owner), notification, disable_web_page_preview=True,
                                           reply_markup=reply_button)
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

