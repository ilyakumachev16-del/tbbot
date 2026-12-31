import unittest
from aiogram.types import SharedUser, UsersShared
from actions import handle
from storage import initial
import controls as ui


class Appointments(unittest.TestCase):
    def setUp(self):
        self.db = initial()
        self.staff = self.db['staff']
        self.staff['2'] = dict(role='admin', venue='1', name='Admin')
        self.staff['3'] = dict(role='waiter', venue='1', name='Waiter')
        self.staff['4'] = dict(role='waiter', venue='2', name='Other')
        self.dialogs = {}

    def send(self, uid, text='', shared=None):
        msg, self.keyboard, self.dialogs[uid] = handle(
            self.db,uid,'1',text,'Name','demo_bot',self.dialogs.get(uid),shared)
        return msg

    def choose(self,*ids):
        self.send('1','/admin')
        buttons = {b.text:b for row in self.keyboard.keyboard for b in row}
        self.assertIsNone(buttons[ui.PICK_ADMINS].request_users)
        self.send('1',ui.PICK_ADMINS)
        buttons = {b.text:b for row in self.keyboard.keyboard for b in row}
        request = buttons[ui.MANY].request_users
        self.assertGreater(request.request_id,0)
        self.assertNotEqual(request.request_id,buttons[ui.ONE].request_users.request_id)
        self.assertEqual(request.max_quantity,10)
        return self.send('1',shared=UsersShared(request_id=request.request_id,
                         users=[SharedUser(user_id=i,first_name='Test') for i in ids]))

    def link(self, uid):
        self.choose(uid)
        return '/start '+self.send('1',ui.LINK_ADMIN).split('?start=')[1]

    def test_promote_and_add(self):
        self.assertIn('повышение',self.choose(1,2,3,4,5,5))
        self.assertEqual(self.staff['3']['role'],'waiter')
        self.assertNotIn('5',self.staff)
        self.assertIn('администраторов: 2', self.send('1',ui.GRANT_ADMINS))
        self.assertEqual(self.staff['3']['role'],'admin')
        self.assertEqual(self.staff['5']['role'],'admin')
        self.assertEqual(self.staff['4']['venue'],'2')
        self.assertNotIn('1',self.staff)
        self.assertIn('Админ-панель',self.send('3','/admin'))

    def test_bound_link(self):
        link = self.link(5)
        self.assertNotIn('5',self.staff)
        self.assertIn('другому',self.send('6',link))
        self.assertIn('Вы администратор',self.send('5',link))
        self.assertFalse(self.db['links'])
        self.send('1',ui.REVOKE)
        self.send('1','5')
        self.send('1',ui.SAVE)
        self.send('5',link)
        self.assertNotIn('5',self.staff)

    def test_revoke_before_join(self):
        link = self.link(5)
        self.send('1',ui.REVOKE)
        self.send('1','5')
        self.send('1',ui.SAVE)
        self.send('5',link)
        self.assertNotIn('5',self.staff)

    def test_expired_promotion(self):
        link = self.link(3)
        next(iter(self.db['links'].values()))['until'] = 1
        self.send('3',link)
        self.assertEqual(self.staff['3']['role'],'waiter')

    def test_only_owner(self):
        self.send('2','/admin')
        self.assertFalse(any(b.text == ui.PICK_ADMINS for row in self.keyboard.keyboard for b in row))
        rid = self.dialogs['2']['request_id']
        self.assertIn('Недостаточно',self.send('2',shared=UsersShared(
            request_id=-rid,users=[SharedUser(user_id=5)])))
        for command in [ui.PICK_ADMINS, ui.GRANT_ADMINS, ui.LINK_ADMIN]:
            self.assertIn('Недостаточно',self.send('2',command))
        self.assertNotIn('5',self.staff)

    def test_changed_roles_and_cancellation(self):
        self.choose(3,5)
        self.send('1',ui.CANCEL)
        self.send('1',ui.GRANT_ADMINS)
        self.assertNotIn('5',self.staff)
        self.choose(3,5)
        del self.staff['3']
        self.send('1',ui.GRANT_ADMINS)
        self.assertNotIn('5',self.staff)
        self.assertNotIn('3',self.staff)

    def test_existing_waiter_without_picker(self):
        self.send('1','/promote')
        label = next(b.text for row in self.keyboard.keyboard for b in row if b.text.startswith('⬆️'))
        self.assertIn('Waiter',label)
        self.assertIn('повышение',self.send('1',label))
        self.assertEqual(self.staff['3']['role'],'waiter')
        self.send('1',ui.GRANT_ADMINS)
        self.assertEqual(self.staff['3']['role'],'admin')

    def test_promotion_by_forward(self):
        from aiogram.types import MessageOriginUser, User, MessageOriginHiddenUser
        self.send('1','/promote')
        def forward(origin):
            msg, _, self.dialogs['1'] = handle(self.db,'1','1','','','demo_bot',
                                                self.dialogs['1'],forwarded=origin)
            return msg
        self.assertIn('скрыл',forward(MessageOriginHiddenUser(
            type='hidden_user',date=1700000000,sender_user_name='Оля')))
        sender=User(id=88,is_bot=False,first_name='Оля')
        origin=MessageOriginUser(type='user',date=1700000000,sender_user=sender)
        self.assertIn('Оля · 88',forward(origin))
        self.assertNotIn('88',self.staff)
        self.send('1',ui.GRANT_ADMINS)
        self.assertEqual(self.staff['88']['role'],'admin')

    def test_single_user(self):
        self.assertIn('Недостаточно',self.send('2','/promote'))
        self.send('1','/promote')
        rid=self.dialogs['1']['request_id']
        self.assertTrue(0 < rid < 2**31)
        self.send('1',shared=UsersShared(request_id=rid,users=[SharedUser(user_id=99)]))
        self.assertIn('start=',self.send('1',ui.LINK_ADMIN))
        self.assertNotIn('99',self.staff)
