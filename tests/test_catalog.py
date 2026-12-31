import unittest
from catalog import search, pages
from menu import menu_data
import controls as ui


class MenuTest(unittest.TestCase):
    def test_existing(self):
        for name in menu_data:
            self.assertEqual(search(menu_data, name), [name])
        self.assertEqual(search(menu_data, '!!'), [])
        self.assertEqual(sum(len(p.splitlines()) for p in pages(menu_data)), len(menu_data))

    def test_buttons(self):
        for role in ['waiter', 'admin', 'owner']:
            items = {b.text for row in ui.home(role).keyboard for b in row}
            self.assertEqual(bool(items.intersection(ui.MANAGE)), role != 'waiter')
            self.assertEqual(bool(items.intersection(ui.OWNER_ONLY)), role == 'owner')
