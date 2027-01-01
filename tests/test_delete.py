import unittest
from copy import deepcopy

from actions import handle
from storage import initial
import controls as ui
from aiogram.types import SharedUser, UsersShared


class DeleteDish(unittest.TestCase):
    def setUp(self):
        self.db = initial()
        self.dialogs = {}
        self.menu = self.db['venues']['1']['menu']
        self.dish = 'Салат Цезарь с курицей'
        self.other = 'Салат Цезарь с креветками на гриле'

    def send(self, uid, *messages, shared=None):
        for text in messages:
            result, keyboard, self.dialogs[uid] = handle(
                self.db, uid, '1', text, 'test', 'demo_bot',
                self.dialogs.get(uid), shared=shared)
        return result

    def promote(self):
        self.send('1', '/promote')
        request_id = self.dialogs['1']['request_id']
        self.send('1', '', shared=UsersShared(request_id=request_id, users=[SharedUser(user_id=2)]))
        self.send('1', ui.GRANT_ADMINS)
        self.assertEqual(self.db['staff']['2']['role'], 'admin')

    def test_new_admin_can_delete_using_partial_name(self):
        self.promote()
        self.send('2', '/start', '/admin', ui.DELETE)
        before = deepcopy(self.menu)
        response = self.send('2', 'цезарь')
        self.assertIn(self.dish, response)
        self.assertIn(self.other, response)
        self.assertEqual(self.menu, before)
        num = str(self.dialogs['2']['matches'].index(self.dish)+1)
        self.assertIn(self.dish, self.send('2', num))
        self.assertEqual(self.menu, before)
        self.assertIn('Удалено', self.send('2', ui.CONFIRM))
        self.assertNotIn(self.dish, self.menu)
        self.assertIn(self.other, self.menu)
        self.assertEqual(self.db['venues']['1']['revision'], 1)
        self.assertIn('устарело', self.send('2', ui.CONFIRM))

    def test_miss_retry_cancel_without_mutation(self):
        self.promote()
        before = deepcopy(self.menu)
        self.send('2', ui.DELETE)
        self.assertIn('не найдено', self.send('2', 'zzzzzzz'))
        self.assertIn(self.dish, self.send('2', self.dish))
        self.send('2', ui.CANCEL)
        self.assertIn('устарело', self.send('2', ui.CONFIRM))
        self.assertEqual(self.menu, before)

    def test_waiter_and_revoked_admin_cannot_delete(self):
        self.promote()
        self.db['staff']['3'] = dict(role='waiter', venue='1', name='waiter')
        self.assertIn('Недостаточно', self.send('3', ui.DELETE))
        self.assertIn('Недостаточно', self.send('3', ui.CONFIRM))
        self.send('2', ui.DELETE, self.dish)
        self.send('1', ui.REVOKE, '2', ui.SAVE)
        self.send('2', ui.CONFIRM)
        self.assertIn(self.dish, self.menu)

    def test_admin_venue_isolation_and_stale_selection(self):
        self.promote()
        self.send('1', ui.CREATE, 'Другой ресторан')
        self.db['venues']['2']['menu'][self.dish] = deepcopy(self.menu[self.dish])
        self.send('2', ui.DELETE, 'цезарь')
        self.send('1', ui.VENUES, '1', ui.DELETE, self.other, ui.CONFIRM)
        self.assertIn('изменилось', self.send('2', '1'))
        self.send('2', ui.DELETE, self.dish, ui.CONFIRM)
        self.assertNotIn(self.dish, self.menu)
        self.assertIn(self.dish, self.db['venues']['2']['menu'])

    def test_expired_confirmation_and_typo(self):
        self.promote()
        self.send('2', ui.DELETE, 'цез кур')
        self.assertIn(self.dish, self.dialogs['2']['matches'])
        self.send('2', str(self.dialogs['2']['matches'].index(self.dish)+1))
        self.dialogs['2']['expires'] = 0
        self.assertIn('устарело', self.send('2', ui.CONFIRM))
        self.assertIn(self.dish, self.menu)

    def test_category_selection_by_button(self):
        self.promote()
        before = deepcopy(self.menu)
        response = self.send('2', ui.DELETE)
        self.assertIn('Выберите категорию', response)
        groups = self.dialogs['2']['groups']
        salads = next(key for key, label in groups.items() if 'Салаты' in label)
        response = self.send('2', salads)
        self.assertIn('Салаты', response)
        while self.dish not in self.dialogs['2']['matches']:
            self.assertLess(self.dialogs['2']['page'], 2)
            self.send('2', ui.NEXT)
        button = next(k for k, v in self.dialogs['2']['options'].items() if v == self.dish)
        self.assertIn(self.dish, self.send('2', button))
        self.assertEqual(self.menu, before)
        self.assertIn('Удалено', self.send('2', ui.CONFIRM))
        self.assertNotIn(self.dish, self.menu)
        self.assertIn(self.other, self.menu)

    def test_pagination_back_and_search(self):
        self.promote()
        before = deepcopy(self.menu)
        self.send('2', ui.DELETE)
        breakfast = next(k for k, v in self.dialogs['2']['groups'].items() if 'Завтраки' in v)
        self.send('2', breakfast)
        first = self.dialogs['2']['matches'][:]
        self.send('2', ui.NEXT)
        self.assertNotEqual(first, self.dialogs['2']['matches'])
        self.send('2', ui.PREV)
        self.assertEqual(first, self.dialogs['2']['matches'])
        self.send('2', ui.CATEGORIES)
        self.assertIn('groups', self.dialogs['2'])
        self.send('2', ui.SEARCH, 'цез кур')
        self.assertIn(self.dish, self.dialogs['2']['matches'])
        self.send('2', ui.CANCEL)
        self.assertEqual(self.menu, before)

    def test_empty_menu(self):
        self.send('1', ui.CREATE, 'Пустой ресторан')
        self.assertIn('пустое', self.send('1', ui.DELETE))
        self.assertEqual(self.dialogs['1']['step'], 'panel')
