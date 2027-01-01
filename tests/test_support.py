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


class TwoWay(unittest.IsolatedAsyncioTestCase):
    async def test_reply_routing_permissions_and_retry(self):
        with patch.dict(os.environ, {'BOT_TOKEN':'123:fake','OWNER_ID':'','SHEETS_URL':'','SHEETS_KEY':''}):
            import main
        state = initial()
        state['staff']['2'] = dict(role='waiter', venue='1', name='A', grant='first')
        state['staff']['3'] = dict(role='admin', venue='1', name='B', grant='second')
        class Memory:
            async def apply(self, uid, mid, action):
                return action(state)
            async def request(self, op):
                return dict(version=1, state=state)
        def msg(mid, uid, text, reply=None):
            data = dict(message_id=mid, date=1700000000, chat=dict(id=uid, type='private'),
                        text=text)
            data['from'] = dict(id=uid, is_bot=False, first_name='Employee')
            if reply:
                data['reply_to_message'] = reply
            return data
        def botmsg(mid, uid, text):
            data = msg(mid, uid, text)
            data['from'] = dict(id=123, is_bot=True, first_name='Bot')
            return data
        async def submit(mid, uid, text, reply=None):
            await main.dp.feed_update(main.bot, Update.model_validate(dict(
                update_id=mid, message=msg(mid, uid, text, reply))))
        async def click(mid, uid, data):
            await main.dp.feed_update(main.bot, Update.model_validate(dict(
                update_id=mid, callback_query=dict(id=str(mid), chat_instance='test',
                    data=data, message=botmsg(mid, uid, 'Обращение'),
                    **{'from':dict(id=uid,is_bot=False,first_name='Test')}))))
        from aiogram.types import Message
        from aiogram.methods import SendMessage
        import support
        from aiogram.types import User
        prompt_seq = 100
        async def api(bot, method, **kwargs):
            nonlocal prompt_seq
            if isinstance(method, SendMessage):
                prompt_seq += 1
                return Message.model_validate(botmsg(prompt_seq, method.chat_id, method.text))
            return True
        me = User(id=123,is_bot=True,first_name='Test',username='demo_bot')
        with patch.multiple(main,owner='1',key='test'*8,store=Memory(),dialogs={},support_sent={},support_replies={}), \
             patch.object(main.bot,'me',AsyncMock(return_value=me)), \
             patch.object(main.bot,'send_message',AsyncMock()) as deliver, \
             patch.object(main.bot.session,'make_request',AsyncMock(side_effect=api)) as send:
            await submit(1,2,ui.SUPPORT)
            await submit(2,2,'Проблема A')
            data_a = deliver.call_args.kwargs['reply_markup'].inline_keyboard[0][0].callback_data
            await submit(3,3,ui.SUPPORT)
            await submit(4,3,'Проблема B')
            data_b = deliver.call_args.kwargs['reply_markup'].inline_keyboard[0][0].callback_data
            self.assertLessEqual(len(data_a.encode()),64)
            await click(5,2,data_a)
            self.assertFalse(main.support_replies)
            await click(6,1,data_a)
            a = main.support_replies['1']['prompt']
            await click(7,1,data_b)
            b = main.support_replies['1']['prompt']
            await submit(8,1,'Нельзя отправить A',botmsg(a,1,support.PROMPT))
            self.assertEqual(deliver.await_count,2)
            deliver.side_effect = RuntimeError('test')
            await submit(9,1,'Ответ B',botmsg(b,1,support.PROMPT))
            self.assertIn('1',main.support_replies)
            deliver.side_effect = None
            await submit(10,1,'Ответ B',botmsg(b,1,support.PROMPT))
            self.assertEqual(deliver.call_args.args[0],3)
            self.assertIn('Ответ B',deliver.call_args.args[1])
            self.assertNotIn('1',main.support_replies)
            await click(11,1,data_a)
            a = main.support_replies['1']['prompt']
            del state['staff']['2']
            await submit(12,1,'Не отправлять',botmsg(a,1,support.PROMPT))
            self.assertEqual(deliver.await_count,4)
            self.assertNotIn('1',main.support_replies)
            await click(13,1,data_b)
            await submit(14,1,'/cancel')
            self.assertNotIn('1',main.support_replies)
            self.assertEqual(deliver.await_count,4)

    def test_signed_reply_expiry_and_grant(self):
        import support
        state = initial()
        state['staff']['2'] = dict(role='waiter', venue='1', grant='old')
        data = support.token('key','1','2',('1','waiter','old'),now=100)
        self.assertEqual(support.recipient(data,'key','1',state,now=101)[0],'2')
        self.assertIsNone(support.recipient(data.replace('sr:2:', 'sr:3:'),'key','1',state,now=101))
        self.assertIsNone(support.recipient(data,'key','1',state,now=100+support.LIFETIME))
        state['staff']['2']['grant'] = 'new'
        self.assertIsNone(support.recipient(data,'key','1',state,now=101))
