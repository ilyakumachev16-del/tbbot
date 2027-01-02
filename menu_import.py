"""Bounded, deterministic imports. No external services or inferred allergens."""
from io import BytesIO
from pathlib import PurePath
from zipfile import ZipFile

from catalog import normalize, FIELDS
from categories import GROUPS, category

MAX_FILE = 2 * 1024 * 1024
MAX_ROWS = 200
MAX_COLUMNS = 40
MAX_XML = 20 * 1024 * 1024
UNKNOWN_ALLERGENS = 'Не указаны — уточните у кухни'
UNKNOWN_PAIRS = 'Не указаны'

ALIASES = {
    'название': ('название', 'название блюда', 'блюдо', 'наименование', 'наименование блюда', 'name', 'dish'),
    'состав': ('состав', 'ингредиенты', 'состав блюда', 'ingredients'),
    'аллергены': ('аллергены', 'аллерген', 'allergens'),
    'пары': ('товары пары', 'пары', 'рекомендации', 'с чем подавать', 'pairings'),
    'категория': ('категория', 'раздел', 'группа', 'category'),
}
HEADERS = {normalize(alias): field for field, names in ALIASES.items() for alias in names}
CATEGORY_NAMES = {normalize(group): group for group in GROUPS}
CATEGORY_NAMES.update({'горячие блюда': '🥩 Горячее', 'десерт': '🍰 Десерты', 'салат': '🥗 Салаты'})
LIMITS = {'название': 100, 'состав': 800, 'аллергены': 350, 'пары': 350, 'категория': 64}


class ImportErrorMessage(ValueError):
    """Only these controlled messages may be shown to Telegram users."""


def field(value):
    return HEADERS.get(normalize(str(value or '')))


def safe_value(value):
    if value is None:
        return ''
    return str(value).strip()


def check_archive(data, suffix):
    if not data or len(data) > MAX_FILE:
        raise ImportErrorMessage('Размер файла должен быть не более 2 МБ.')
    with ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if (len(members) > 500 or sum(m.file_size for m in members) > MAX_XML
                or any(m.flag_bits & 1 for m in members)):
            raise ImportErrorMessage('Слишком сложный или защищённый файл. Сохраните обычную копию.')
        expected = 'xl/workbook.xml' if suffix == '.xlsx' else 'word/document.xml'
        if expected not in archive.namelist():
            raise ImportErrorMessage('Содержимое файла не соответствует формату.')
        for member in members:
            if member.filename.lower().endswith(('.xml', '.rels')):
                xml = archive.read(member).replace(b'\x00', b'').upper()
                if b'<!DOCTYPE' in xml or b'<!ENTITY' in xml:
                    raise ImportErrorMessage('Файл содержит неподдерживаемые XML-данные.')


def table_rows(rows, source):
    columns = None
    for index, raw in enumerate(rows, 1):
        values = [safe_value(v) for v in raw]
        if not any(values):
            continue
        if columns is None:
            columns = {i: field(value) for i, value in enumerate(values) if field(value)}
            if len(set(columns.values())) != len(columns):
                raise ImportErrorMessage(f'{source}: повторяющиеся заголовки.')
            if not {'название', 'состав'} <= set(columns.values()):
                raise ImportErrorMessage(f'{source}: нужны заголовки «Название» и «Состав».')
            continue
        yield f'{source}, строка {index}', {name: values[i] if i < len(values) else ''
                                           for i, name in columns.items()}


def excel_rows(data):
    from openpyxl import load_workbook
    book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        for index, sheet in enumerate(book.worksheets, 1):
            # Reject excessive dimensions before openpyxl iterates sparse rows.
            if sheet.max_row is not None and sheet.max_row > 1000 or (
                    sheet.max_column is not None and sheet.max_column > MAX_COLUMNS):
                raise ImportErrorMessage(f'Лист {index}: слишком большая таблица.')
            sheet.reset_dimensions()  # do not trust dimensions that underreport actual cells
            def values():
                for number, row in enumerate(sheet.iter_rows(), 1):
                    if number > 1000 or len(row) > MAX_COLUMNS:
                        raise ImportErrorMessage(f'Лист {index}: слишком большая таблица.')
                    if any(cell.data_type in ('f', 'e') for cell in row):
                        raise ImportErrorMessage(f'Лист {index}, строка {number}: замените формулы и ошибки обычным текстом.')
                    yield [cell.value for cell in row]
            yield from table_rows(values(), f'Лист {index}')
    finally:
        book.close()


def word_rows(data):
    from docx import Document
    doc = Document(BytesIO(data))
    if doc.tables:
        for index, table in enumerate(doc.tables, 1):
            if len(table.columns) > MAX_COLUMNS or len(table.rows) > 1000:
                raise ImportErrorMessage(f'Таблица {index}: слишком большая таблица.')
            yield from table_rows(([cell.text for cell in row.cells] for row in table.rows),
                                  f'Таблица {index}')
    # Also recognise explicitly labelled cards, never guess from prose or images.
    current = {}
    start = 0
    for index, paragraph in enumerate(doc.paragraphs, 1):
        for line in paragraph.text.splitlines():
            if not line.strip():
                continue
            label, sep, value = line.partition(':')
            key = field(label) if sep else None
            if key == 'название':
                if current:
                    yield f'Карточка, абзац {start}', current
                current = {key: value.strip()}
                start = index
            elif key and current:
                if key in current:
                    raise ImportErrorMessage(f'Абзац {index}: поле указано дважды.')
                current[key] = value.strip()
            elif current:
                raise ImportErrorMessage(f'Абзац {index}: используйте подписанные поля «Название:», «Состав:», «Аллергены:», «Товары-пары:», «Категория:».')
            elif key:
                raise ImportErrorMessage(f'Абзац {index}: начните карточку с «Название:».')
    if current:
        yield f'Карточка, абзац {start}', current


def parse(filename, data):
    suffix = PurePath(filename or '').suffix.lower()
    if suffix not in ('.xlsx', '.docx'):
        raise ImportErrorMessage('Поддерживаются только файлы .xlsx и .docx. Старые .xls и .doc пересохраните.')
    try:
        check_archive(data, suffix)
        rows = excel_rows(data) if suffix == '.xlsx' else word_rows(data)
        result = {}
        seen = set()
        for source, values in rows:
            if len(result) >= MAX_ROWS:
                raise ImportErrorMessage(f'В одном файле не более {MAX_ROWS} блюд.')
            for key, value in values.items():
                if len(value) > LIMITS[key]:
                    raise ImportErrorMessage(f'{source}: слишком длинное поле «{key}» (до {LIMITS[key]} символов).')
            name = values.get('название', '')
            norm = normalize(name)
            if len(norm) < 2 or name.startswith('/') or '\n' in name or '\r' in name:
                raise ImportErrorMessage(f'{source}: неверное или пустое название.')
            if norm in seen:
                raise ImportErrorMessage(f'{source}: повтор названия внутри файла — «{name}».')
            if not values.get('состав'):
                raise ImportErrorMessage(f'{source}: заполните состав блюда.')
            seen.add(norm)
            details = {key: values.get(key, '') for key in FIELDS}
            # A missing value is never interpreted as an allergen-free declaration.
            if details['аллергены'] in ('', '-', '—', '–'):
                details['аллергены'] = UNKNOWN_ALLERGENS
            details['пары'] = details['пары'] or UNKNOWN_PAIRS
            group = values.get('категория', '')
            if '\n' in group or '\r' in group:
                raise ImportErrorMessage(f'{source}: категория должна быть одной строкой.')
            details['категория'] = CATEGORY_NAMES.get(normalize(group), group) if group else category(name, {})
            result[name] = details
        if not result:
            raise ImportErrorMessage('Не найдено ни одного блюда. Используйте таблицу с заголовками или подписанные карточки Word.')
        return result
    except ImportErrorMessage:
        raise
    except Exception as exc:
        # Library messages may include internal paths or user input; never expose them.
        raise ImportErrorMessage('Не удалось прочитать файл. Убедитесь, что он не повреждён и не защищён паролем.') from exc


def templates():
    """Return two blank templates; no sample dishes can be accidentally imported."""
    from openpyxl import Workbook
    from docx import Document
    headers = ('Название', 'Состав', 'Аллергены', 'Товары-пары', 'Категория')
    book = Workbook()
    sheet = book.active
    sheet.title = 'Меню'
    sheet.append(headers)
    sheet.freeze_panes = 'A2'
    for letter, width in zip('ABCDE', (32, 60, 35, 35, 25)):
        sheet.column_dimensions[letter].width = width
    xlsx = BytesIO()
    book.save(xlsx)
    doc = Document()
    table = doc.add_table(rows=2, cols=len(headers))
    table.style = 'Table Grid'
    for cell, label in zip(table.rows[0].cells, headers):
        cell.text = label
    docx = BytesIO()
    doc.save(docx)
    return [('Меню.xlsx', xlsx.getvalue()), ('Меню.docx', docx.getvalue())]
