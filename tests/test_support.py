import os
import unittest
from unittest.mock import patch, AsyncMock
from aiogram.types import User, Update
from actions import handle, SupportRequest
from storage import initial
import controls as ui


class Support(unittest.TestCase):
    def setUp(self):
        self.db = initial()
        self.db['staff']['2'] = dict(role='waiter', venue='1', name='Test')
        self.dialog = None

    def send(self, text, uid='2', owner='1'):
        answer, _, self.dialog = handle(self.db, uid, owner, text, 'Test', 'bot', self.dialog)
        return answer

    def test_staff_and_owner(self):
        for role, uid in [('waiter', '2'), ('admin', '2'), ('owner', '1')]:
            self.db['staff']['2']['role'] = role
            self.dialog = None
            self.assertIn('Напишите', self.send(ui.SUPPORT, uid))
            result = self.send('Не открывается меню', uid)
            self.assertIsInstance(result, SupportRequest)
            self.assertEqual(result.text, 'Не открывается меню')
            self.assertEqual(result.role, role)

    def test_cancel_and_revoked(self):
        self.send(ui.SUPPORT)
        self.send(ui.CANCEL)
        self.assertNotIsInstance(self.send('Картофель фри'), SupportRequest)
        self.send(ui.SUPPORT)
        del self.db['staff']['2']
        self.assertNotIsInstance(self.send('Помогите'), SupportRequest)

    def test_invalid_and_unconfigured(self):
        self.assertIn('Напишите', self.send('/help'))
        self.assertIn('2000', self.send('a' * 2001))
        self.assertIn('текстовое', self.send('/admin'))
        self.assertIn('недоступна', self.send(ui.SUPPORT, owner=''))


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_real_dispatch_success_failure_and_routing(self):
        with patch.dict(os.environ, {'BOT_TOKEN':'123:fake','OWNER_ID':'','SHEETS_URL':'','SHEETS_KEY':''}):
            import main
        state = initial()
        state['staff']['2'] = dict(role='admin', venue='1', name='Test')
        class Memory:
            async def apply(self, uid, mid, action):
                return action(state)
        async def submit(mid, text):
            update = Update.model_validate(dict(update_id=mid, message={
                'message_id':mid,'date':1700000000,'chat':{'id':2,'type':'private'},
                'from':{'id':2,'is_bot':False,'first_name':'Тест','username':'employee'}, 'text':text}))
            await main.dp.feed_update(main.bot, update)
        me = User(id=123,is_bot=True,first_name='Test',username='demo_bot')
        with patch.multiple(main,owner='1',store=Memory(),dialogs={},support_sent={}), \
             patch.object(main.bot,'me',AsyncMock(return_value=me)), \
             patch.object(main.bot,'send_message',AsyncMock()) as deliver, \
             patch.object(main.bot.session,'make_request',AsyncMock()) as send:
            await submit(1, ui.SUPPORT)
            deliver.side_effect = RuntimeError('test')
            await submit(2, 'Проблема')
            self.assertIn('Не удалось',send.call_args.args[1].text)
            self.assertEqual(main.dialogs['2']['step'],'support')
            deliver.side_effect = None
            await submit(3, 'Проблема')
            self.assertEqual(deliver.call_args.args[0],1)
            self.assertIn('Проблема',deliver.call_args.args[1])
            self.assertIn('@employee',deliver.call_args.args[1])
            self.assertIn('отправлено',send.call_args.args[1].text)
            self.assertNotIn('2',main.dialogs)
            await submit(4, ui.SUPPORT)
            await submit(5, 'Повтор')
            self.assertEqual(deliver.await_count,2)
            self.assertIn('минуту',send.call_args.args[1].text)
