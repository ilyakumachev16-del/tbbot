import os
import unittest
from unittest.mock import patch, AsyncMock
from aiogram.types import UsersShared, SharedUser, User, Update
from storage import initial
from actions import handle
import controls as ui


class Hiring(unittest.TestCase):
    def setUp(self):
        self.db = initial()
        self.db['staff']['2'] = dict(role='admin', venue='1', name='Admin')
        self.db['staff']['3'] = dict(role='waiter', venue='2', name='Other')
        self.dialog = None
        self.uid = '2'

    def send(self, text='', shared=None):
        answer, self.kb, self.dialog = handle(
            self.db, self.uid, '1', text, '', 'demo_bot', self.dialog, shared)
        return answer

    def choose(self, *ids):
        self.send('/admin')
        picker = next(b.request_users for row in self.kb.keyboard for b in row if b.request_users)
        self.assertFalse(picker.user_is_bot)
        self.assertEqual(picker.max_quantity,10)
        return UsersShared(request_id=picker.request_id,
                           users=[SharedUser(user_id=i,first_name='Test') for i in ids])

    def test_batch_and_first_entry(self):
        batch = self.choose(1,2,3,4,4,5000000000)
        self.send(shared=batch)
        self.assertNotIn('4',self.db['staff'])
        self.assertIn('Добавлено официантов: 2',self.send(ui.GRANT))
        self.assertEqual(self.db['staff']['3']['venue'],'2')
        self.assertEqual(self.db['staff']['2']['role'],'admin')
        self.uid='5000000000'
        self.assertIn('Первый ресторан',self.send('/start staff'))
        self.assertIn('Недостаточно',self.send('/admin'))
        self.uid='6'
        self.assertIn('Нет доступа',self.send('/start staff'))

    def test_stale_and_cancel(self):
        batch = self.choose(4)
        self.send('/admin')
        self.assertIn('устарел',self.send(shared=batch))
        self.send(shared=self.choose(4))
        self.send(ui.CANCEL)
        self.send(ui.GRANT)
        self.assertNotIn('4',self.db['staff'])

    def test_revoked_manager(self):
        self.send(shared=self.choose(4))
        self.db['staff']['2']['role']='waiter'
        self.assertIn('Недостаточно',self.send(ui.GRANT))
        self.assertNotIn('4',self.db['staff'])

    def test_changed_role_not_overwritten(self):
        self.send(shared=self.choose(4))
        self.db['staff']['4'] = dict(role='admin',venue='1',name='New')
        self.send(ui.GRANT)
        self.assertEqual(self.db['staff']['4']['role'],'admin')


class TelegramFlow(unittest.IsolatedAsyncioTestCase):
    async def test_service_message_dispatch(self):
        with patch.dict(os.environ, {'BOT_TOKEN':'123:fake','OWNER_ID':'','SHEETS_URL':'','SHEETS_KEY':''}):
            import main
        state = initial()
        class Memory:
            async def apply(self, uid, mid, action):
                return action(state)
        async def submit(mid, **fields):
            update = Update.model_validate(dict(update_id=mid,message={
                'message_id':mid,'date':1700000000,'chat':{'id':1,'type':'private'},
                'from':{'id':1,'is_bot':False,'first_name':'Owner'}, **fields}))
            await main.dp.feed_update(main.bot,update)
        me = User(id=123,is_bot=True,first_name='Test',username='demo_bot')
        with patch.multiple(main,owner='1',store=Memory(),dialogs={}), \
             patch.object(main.bot,'me',AsyncMock(return_value=me)), \
             patch.object(main.bot.session,'make_request',AsyncMock()) as send:
            await submit(1,text='/admin')
            keyboard=send.call_args.args[1].reply_markup
            request=next(b.request_users for row in keyboard.keyboard for b in row if b.request_users)
            await submit(2, users_shared=dict(request_id=request.request_id,
                                           users=[dict(user_id=8,first_name='Оля')]))
            self.assertIn('Оля',send.call_args.args[1].text)
            await submit(3,text=ui.GRANT)
            self.assertEqual(state['staff']['8']['role'],'waiter')
            self.assertEqual(send.await_count,3)
