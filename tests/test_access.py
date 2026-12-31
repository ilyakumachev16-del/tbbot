import asyncio
import unittest
from copy import deepcopy
from actions import handle
from storage import initial, Sheets
import controls as u


class Access(unittest.TestCase):
    def setUp(self):
        self.db = initial()
        self.dialogs = {}

    def send(self, uid, *messages):
        for text in messages:
            result, _, self.dialogs[uid] = handle(self.db, uid, '1', text, 'name', 'demo_bot', self.dialogs.get(uid))
        return result

    def invite(self, uid):
        return '/start ' + self.send(uid, u.INVITE).split('start=')[1]

    def test_staff(self):
        self.assertIn('приглашению', self.send('4', 'Картофель фри'))
        self.send('1', u.APPOINT,'2',u.SAVE)
        link = self.invite('2')
        self.send('3', link)
        self.assertIn('недействительна', self.send('4',link))
        self.assertIn('Состав', self.send('3','Картофель фри'))
        for command in [*u.MANAGE, *u.OWNER_ONLY, '/admin']:
            self.assertIn('Недостаточно',self.send('3',command))
        self.assertIn('Недостаточно',self.send('2',u.APPOINT))
        pending = self.invite('2')
        self.send('2',u.ADD,'Новый суп')
        self.send('1',u.REVOKE,'2',u.SAVE)
        self.assertIn('приглашению', self.send('2',u.SAVE))
        self.assertIn('недействительна', self.send('4',pending))
        self.send('1',u.REVOKE,'3',u.SAVE)
        self.assertIn('приглашению', self.send('3','Картофель фри'))

    def test_menu(self):
        self.send('1',u.APPOINT,'2',u.SAVE)
        self.send('3',self.invite('2'))
        self.send('2',u.ADD,'Тест','вода','не указаны','чай',u.SAVE)
        self.assertIn('вода',self.send('3','Тест'))
        self.send('1',u.DELETE,'Тест')
        self.send('2',u.EDIT,'Тест','Оставить','сливки','молоко','Оставить',u.SAVE)
        self.assertIn('изменилось',self.send('1',u.CONFIRM))
        self.assertIn('молоко',self.send('3','Тест'))
        self.send('2',u.DELETE,'Тест',u.CANCEL)
        self.assertIn('сливки',self.send('3','Тест'))
        self.send('2',u.DELETE,'Тест',u.CONFIRM)
        self.assertIn('не найдено',self.send('3','Тест'))

    def test_isolation(self):
        self.send('1',u.APPOINT,'2',u.SAVE)
        self.send('1',u.CREATE,'Другой')
        self.assertNotIn('Состав',self.send('1','Картофель фри'))
        self.assertIn('Состав',self.send('2','Картофель фри'))
        self.assertIn('Проверьте',self.send('1',u.REVOKE,'2'))
        self.send('1',u.VENUES,'1')
        self.assertIn('Состав',self.send('1','Картофель фри'))


class Race(unittest.IsolatedAsyncioTestCase):
    async def test_one_winner(self):
        class Fake(Sheets):
            version = 1
            state = initial()
            async def request(self, op, **args):
                await asyncio.sleep(0)
                if op=='read':
                    return dict(version=self.version, state=deepcopy(self.state))
                if args['version']!=self.version:
                    return {'error':'conflict'}
                self.state=args['state']
                self.version += 1
                return dict(version=self.version)
        store = Fake('https://script.google.com/macros/s/test/exec','x'*32)
        link = handle(store.state,'1','1',u.INVITE,'','demo_bot',None)[0].split('start=')[1]
        async def join(uid):
            return await store.apply(uid, 2, lambda state: handle(state,uid,'1','/start '+link,'','',None))
        await asyncio.gather(join('2'),join('3'))
        self.assertEqual(len(store.state['staff']),1)
