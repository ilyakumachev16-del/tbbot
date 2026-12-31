import unittest
from copy import deepcopy

from actions import handle
from catalog import search
from categories import sections
from menu import menu_data
from storage import initial
import controls as ui


class SmartSearch(unittest.TestCase):
    def test_typo_layout_and_shortcuts(self):
        for text in ['цез кур', 'цезарь с курицой', 'wtpfhm c rehbwtq', 'кур цезрь']:
            self.assertEqual(search(menu_data,text), ['Салат Цезарь с курицей'],text)
        self.assertEqual(search(menu_data,'цезар криветки'), ['Салат Цезарь с креветками на гриле'])
        self.assertEqual(search(menu_data,'картошка фри'), ['Картофель фри'])
        self.assertEqual(search(menu_data,'томям'), ['Том-Ям с креветками'])
        self.assertEqual(search(menu_data,'пеперони'), ['Пицца Пепперони'])

    def test_choice(self):
        self.assertEqual(len(search(menu_data,'цезрь')),2)
        self.assertEqual(set(search(menu_data,'карбанара')),{'Пицца Карбонара','Паста Карбонара'})
        self.assertEqual(set(search(menu_data,'фри')),{'Картофель фри','Батат фри'})
        self.assertEqual(len(search(menu_data,'что есть с креветками')),6)
        self.assertIn('Мини картофель',search(menu_data,'что есть с маслом'))
        for invalid in ['без молока','!!!','дракон','салат с крабом','а'*1000]:
            self.assertFalse(search(menu_data,invalid))

    def test_sections(self):
        groups = sections(menu_data)
        self.assertEqual(len(groups),13)
        self.assertCountEqual([n for group in groups.values() for n in group],menu_data.keys())
        self.assertEqual(sections({'Новинка':{}}),{'📋 Другое':['Новинка']})


class Navigation(unittest.TestCase):
    def setUp(self):
        self.db = initial()
        self.dialog = None
        self.uid = '1'

    def send(self,*messages):
        for text in messages:
            result,kb,self.dialog = handle(self.db,self.uid,'1',text,'','',self.dialog)
            self.buttons = [b.text for row in kb.keyboard for b in row] if kb else []
        return result

    def test_navigate(self):
        original = deepcopy(self.db)
        self.send(ui.MENU)
        self.assertIn('🥗 Салаты · 9',self.buttons)
        first = self.send('🥗 Салаты · 9')
        self.assertIn('Страница 1 из 2',first)
        second = self.send(ui.NEXT)
        self.assertIn('Страница 2 из 2',second)
        self.assertIn('Аллергены',self.send('2'))
        self.assertEqual(self.send(ui.BACK),second)
        self.assertEqual(self.send(ui.PREV),first)
        self.send(ui.CATEGORIES, '🍕 Пицца · 6',ui.HOME)
        self.assertIn(ui.ADMIN,self.buttons)
        self.assertNotIn(ui.ADD,self.buttons)
        self.assertEqual(self.db,original)

    def test_admin_navigation(self):
        self.send('/start')
        self.assertCountEqual(self.buttons,[ui.MENU,ui.CATEGORIES,ui.HELP,ui.ADMIN])
        self.assertIn('Админ-панель',self.send(ui.ADMIN))
        self.assertCountEqual(self.buttons,[*ui.MANAGE,*ui.OWNER_ONLY,ui.HOME])
        self.send(ui.STAFF)
        self.assertIn(ui.ADD,self.buttons)
        self.send(ui.ADD,ui.CANCEL)
        self.assertIn(ui.ADD,self.buttons)
        self.send(ui.HOME)
        self.assertNotIn(ui.ADD,self.buttons)
        self.send('/admin',ui.ADD,'Суп дня','вода','не указаны','хлеб',ui.SAVE)
        self.assertIn(ui.ADD,self.buttons)
        self.uid = '2'
        self.db['staff']['2'] = dict(venue='1',role='admin')
        self.send('/start',ui.ADMIN)
        self.assertCountEqual(self.buttons,[*ui.MANAGE,ui.HOME])
        self.db['staff']['2']['role'] = 'waiter'
        self.send('/start')
        self.assertNotIn(ui.ADMIN,self.buttons)
        self.assertIn('Недостаточно',self.send(ui.ADMIN))
        self.assertIn('Недостаточно',self.send('/admin'))
        self.assertNotIn(ui.ADD,self.buttons)

    def test_custom_category(self):
        self.send(ui.ADD,'Суп дня','вода','не указаны','хлеб','🍲 Супы',ui.SAVE)
        self.send(ui.EDIT,'Суп дня','Новый суп','Оставить','Оставить','Оставить',ui.SAVE)
        self.send(ui.MENU)
        self.assertIn('Новый суп',self.send('🍲 Супы · 6'))

    def test_privileges_and_stale_choices(self):
        self.uid = '2'
        self.db['staff']['2'] = dict(venue='1',role='waiter')
        self.send('цезрь')
        self.db['venues']['1']['revision'] += 1
        self.assertIn('изменилось',self.send('1'))
        self.assertIn('Недостаточно',self.send(ui.MENU,ui.ADD))
        self.send('цезрь')
        del self.db['staff']['2']
        self.assertIn('приглашению',self.send('1'))
