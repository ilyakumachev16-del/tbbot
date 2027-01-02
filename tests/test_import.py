import os
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import AsyncMock, patch

from openpyxl import Workbook
from docx import Document
from aiogram.types import Update
from aiogram.methods import SendMessage

from actions import handle, import_access, ImportTemplates
from storage import initial
import controls as ui
import menu_import as imp


def excel(rows, headers=('Название', 'Состав', 'Аллергены', 'Товары-пары', 'Категория')):
    f = BytesIO()
    book = Workbook()
    sheet = book.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    book.save(f)
    return f.getvalue()


def word(rows=None, paragraphs=()):
    doc = Document()
    if rows:
        table = doc.add_table(rows=0, cols=len(rows[0]))
        for row in rows:
            for cell, value in zip(table.add_row().cells, row):
                cell.text = value
    for p in paragraphs:
        doc.add_paragraph(p)
    f = BytesIO()
    doc.save(f)
    return f.getvalue()


class Parser(unittest.TestCase):
    def test_excel_headers_and_empty_allergens(self):
        data = imp.parse('menu.XLSX', excel([['Новый салат', 'томат', '', 'чай', 'Салаты']]))
        self.assertEqual(data['Новый салат']['категория'], '🥗 Салаты')
        self.assertEqual(data['Новый салат']['аллергены'], imp.UNKNOWN_ALLERGENS)
        self.assertEqual(data['Новый салат']['пары'], 'чай')

    def test_word_table_and_cards(self):
        tables = word([['Блюдо', 'Ингредиенты', 'Аллергены'], ['Суп 1', 'сыр', 'молоко']])
        cards = word(paragraphs=['Меню', 'Название: Суп 1', 'Состав: сыр', 'Аллергены: молоко'])
        self.assertEqual(imp.parse('menu.docx', tables), imp.parse('menu.docx', cards))

    def test_reject_invalid_documents(self):
        cases = [
            ('menu.xls', b'abc'),
            ('menu.docx', b'abc'),
            ('menu.xlsx', excel([['Салат', '']])),
            ('menu.xlsx', excel([['Салат', 'сыр'], ['салат', 'сыр']])),
            ('menu.xlsx', excel([['Салат', '=1+2']])),
            ('menu.xlsx', excel([['Салат', 'сыр']], ('Название', 'Цена'))),
            ('menu.docx', word(paragraphs=['Произвольное меню без структуры'])),
            ('menu.xlsx', b'x'*(imp.MAX_FILE+1)),
        ]
        for filename, data in cases:
            with self.subTest(filename=filename), self.assertRaises(imp.ImportErrorMessage):
                imp.parse(filename, data)

    def test_templates_are_blank_and_readable(self):
        for name, data in imp.templates():
            with self.subTest(name=name), self.assertRaisesRegex(imp.ImportErrorMessage, 'ни одного'):
                imp.parse(name, data)

    def test_limit(self):
        with self.assertRaisesRegex(imp.ImportErrorMessage, '200'):
            imp.parse('menu.xlsx', excel([[f'Салат {i}', 'сыр'] for i in range(201)]))


class ImportActions(unittest.TestCase):
    def setUp(self):
        self.db = initial()
        self.db['venues']['2'] = dict(name='Другой', menu={}, revision=0)
        self.db['staff']['2'] = dict(role='admin', venue='2', name='Admin', grant='a')
        self.db['staff']['3'] = dict(role='waiter', venue='2', name='Waiter', grant='b')
        self.dialogs = {}
        self.menu = imp.parse('menu.xlsx', excel([['Новый салат', 'сыр'], ['Новый суп', 'лук']]))

    def send(self, uid, text='', **kwargs):
        answer, keyboard, next_step = handle(self.db, uid, '1', text, 'Test', 'bot',
                                             self.dialogs.get(uid), **kwargs)
        self.dialogs[uid] = next_step
        return answer

    def test_preview_cancel_and_confirm(self):
        old = deepcopy(self.db)
        self.send('2', ui.IMPORT)
        self.assertIsInstance(self.send('2', ui.IMPORT_TEMPLATE), ImportTemplates)
        self.assertIn('Карточка 1 из 2', self.send('2', document=True, imported=self.menu))
        self.assertIn('Карточка 2 из 2', self.send('2', ui.NEXT))
        self.assertEqual(old, self.db)
        self.send('2', ui.CANCEL)
        self.assertIn('устарело', self.send('2', ui.IMPORT_SAVE))
        self.assertEqual(old, self.db)
        self.send('2', ui.IMPORT)
        self.send('2', document=True, imported=self.menu)
        self.assertIn('Добавлено: 2', self.send('2', ui.IMPORT_SAVE))
        self.assertEqual(self.db['venues']['2']['menu'], self.menu)
        self.assertEqual(self.db['venues']['2']['revision'], 1)
        self.assertEqual(self.db['venues']['1'], old['venues']['1'])

    def test_duplicates_are_never_overwritten(self):
        venue = self.db['venues']['2']
        venue['menu']['новый салат'] = {'состав': 'огурец'}
        self.send('2', ui.IMPORT)
        self.assertIn('пропущены): 1', self.send('2', document=True, imported=self.menu))
        self.send('2', ui.IMPORT_SAVE)
        self.assertEqual(venue['menu']['новый салат'], {'состав': 'огурец'})
        self.assertIn('Новый суп', venue['menu'])

    def test_waiter_revocation_revision_and_scope(self):
        self.assertIn('Недостаточно', self.send('3', ui.IMPORT))
        self.assertIn('Недостаточно', self.send('3', document=True, imported=self.menu))
        self.send('2', ui.IMPORT)
        self.send('2', document=True, imported=self.menu)
        self.db['venues']['2']['revision'] += 1
        self.assertIn('устарело', self.send('2', ui.IMPORT_SAVE))
        self.send('2', ui.IMPORT)
        self.send('2', document=True, imported=self.menu)
        self.db['staff']['2']['grant'] = 'new'
        self.assertIn('устарело', self.send('2', ui.IMPORT_SAVE))
        self.send('1', ui.IMPORT)
        self.send('1', document=True, imported=self.menu)
        self.db['active'] = '2'
        self.assertIn('устарело', self.send('1', ui.IMPORT_SAVE))
        self.assertEqual(self.db['venues']['2']['menu'], {})

    def test_bad_file_allows_retry(self):
        self.send('2', ui.IMPORT)
        self.assertIn('Ошибка', self.send('2', document=True, import_error='Ошибка'))
        self.assertTrue(import_access(self.db, '2', '1', self.dialogs['2']))
        self.assertIn('Новых: 2', self.send('2', document=True, imported=self.menu))


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_real_dispatch_document_and_confirmation(self):
        with patch.dict(os.environ, {'BOT_TOKEN':'123:fake','OWNER_ID':'','SHEETS_URL':'','SHEETS_KEY':''}):
            import main
        state = initial()
        state['staff']['2'] = dict(role='admin', venue='1', name='Test', grant='a')
        state['staff']['3'] = dict(role='waiter', venue='1', name='Test')
        data = excel([['Уникальное блюдо', 'сыр']])

        class Memory:
            async def apply(self, uid, mid, action):
                return action(state)
            async def request(self, op):
                return dict(version=1, state=state)

        async def submit(mid, uid, **payload):
            msg = dict(message_id=mid, date=1700000000, chat=dict(id=uid, type='private'),
                       **payload)
            msg['from'] = dict(id=uid, is_bot=False, first_name='Employee')
            await main.dp.feed_update(main.bot, Update.model_validate(dict(update_id=mid, message=msg)))

        async def download(doc, destination, **kwargs):
            destination.write(data)

        async def api(bot, method, **kwargs):
            return True

        from aiogram.types import User
        me = User(id=123, is_bot=True, first_name='Bot', username='demo_bot')
        doc = dict(file_id='file', file_unique_id='unique', file_name='menu.xlsx', file_size=len(data))
        with patch.multiple(main,owner='1',store=Memory(),dialogs={},support_replies={}), \
             patch.object(main.bot, 'me', AsyncMock(return_value=me)), \
             patch.object(main.bot, 'download', AsyncMock(side_effect=download)) as dl, \
             patch.object(main.bot.session,'make_request', AsyncMock(side_effect=api)) as send:
            await submit(1, 3, document=doc)
            dl.assert_not_awaited()
            await submit(2, 2, document=doc)
            dl.assert_not_awaited()
            await submit(3, 2, text=ui.IMPORT)
            await submit(4, 2, document=doc, caption='ignore')
            dl.assert_awaited_once()
            self.assertIn('Предпросмотр', send.call_args.args[1].text)
            self.assertNotIn('Уникальное блюдо', state['venues']['1']['menu'])
            await submit(5, 2, text=ui.IMPORT_SAVE)
            self.assertIn('Уникальное блюдо', state['venues']['1']['menu'])
