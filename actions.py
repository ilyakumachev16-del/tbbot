"""One private Telegram message. No network calls here, so conflicts can be retried."""
import hashlib
import secrets
import time
from dataclasses import dataclass
from aiogram.types import SharedUser, UsersShared

from catalog import FIELDS, LABELS, card, normalize, search, excluded, display
from categories import GROUPS, category, sections
import controls as ui


@dataclass(frozen=True)
class SupportRequest:
    text: str
    venue: str
    role: str


@dataclass(frozen=True)
class ImportTemplates:
    text: str


def import_access(db, uid, owner, dialog):
    if not owner or not dialog or dialog.get('step') not in ('import_file', 'import_preview'):
        return False
    member = db['staff'].get(uid, {})
    role = 'owner' if uid == owner else member.get('role')
    vid = db['active'] if role == 'owner' else member.get('venue')
    scope = (vid, role, 'owner' if role == 'owner' else member.get('grant'))
    return (role in ('owner', 'admin') and vid in db['venues']
            and dialog['scope'] == scope and dialog['expires'] > time.time()
            and dialog['rev'] == db['venues'][vid]['revision'])


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


def handle(db, uid, owner, text, name, username, dialog, shared=None, forwarded=None, document=False, imported=None, import_error=None):
    staff, links, venues = db['staff'], db['links'], db['venues']
    member = staff.get(uid)
    role = 'owner' if uid == owner else member['role'] if member else None
    now = time.time()
    if text == '/start staff' and not role:
        return 'Нет доступа. Попросите администратора добавить вас.', None, None
    if text.startswith('/start '):
        token = digest(text.split(' ', 1)[1])
        invite = links.get(token)
        if invite and invite.get('role') == 'admin':
            if (invite['by'] != owner or invite.get('target') != uid or uid == owner
                    or invite['until'] <= now or invite['venue'] not in venues
                    or (member and (member['role'] != 'waiter' or member['venue'] != invite['venue']))):
                return 'Ссылка недействительна или предназначена другому аккаунту.', None, None
            del links[token]
            member = staff[uid] = dict(role='admin', venue=invite['venue'],
                                       name=name, grant=secrets.token_hex(8))
            return ('Вы администратор • ' + venues[member['venue']]['name'] +
                    '\nОткройте /admin для управления.', ui.home('admin'), None)
    if text.startswith('/start ') and not role:
        key = digest(text.split(' ', 1)[1])
        link = links.get(key)
        if not link or link['until'] <= now:
            return 'Ссылка недействительна. Попросите новую.', None, None
        issuer = staff.get(link['by'], {})
        if link['by'] != owner and (issuer.get('role') != 'admin' or issuer.get('venue') != link['venue']):
            return 'Приглашение отозвано.', None, None
        del links[key]
        member = staff[uid] = dict(role='waiter', name=name, venue=link['venue'], grant=secrets.token_hex(8))
        role = 'waiter'
        text = '/start'
    if not role:
        return f'Доступ по приглашению. Ваш Telegram ID — {uid}.', None, None

    vid = db['active'] if role == 'owner' else member['venue']
    venue = venues[vid]
    menu = venue['menu']
    title = venue['name']
    scope = (vid, role, 'owner' if role == 'owner' else member.get('grant'))
    if not dialog or dialog['scope'] != scope or dialog['expires'] <= now:
        dialog = {}
    step = dialog.get('step')
    manager = role in ('owner', 'admin')

    def done(msg):
        return msg, ui.home(role), None

    def admin_done(msg):
        request_id = secrets.randbelow(2**31 - 1) + 1
        return msg, ui.admin_panel(role, request_id), dict(
            step='panel', request_id=request_id, scope=scope, expires=now+1200)

    admin_steps = ('promote', 'confirm_admins', 'confirm_staff', 'switch', 'create', 'target', 'grant', 'select', 'delete_select', 'delete', 'form', 'save', 'category', 'import_file', 'import_preview')

    def ask(msg, step, buttons=(), **kw):
        rows = [[x] for x in buttons] + [[ui.CANCEL]]
        return msg, ui.keyboard(rows), dict(step=step, scope=scope, expires=now+1200, **kw)

    def import_prompt(note=''):
        return ask(note + f'{title} • Импорт меню\n'
                   'Пришлите Excel (.xlsx) или Word (.docx) как файл, до 2 МБ и 200 блюд.\n'
                   'Таблица: Название | Состав | Аллергены | Товары-пары | Категория.\n'
                   'В Word также можно использовать карточки с полями «Название:», «Состав:» и т. д.\n'
                   'Название и состав обязательны. Существующие блюда не изменяются. '
                   'Пустые аллергены отмечаются как неизвестные. После просмотра подтвердите импорт.',
                   'import_file', [ui.IMPORT_TEMPLATE], rev=venue['revision'])

    def import_preview(new, skipped, page=0):
        names = list(new)
        page = max(0, min(page, len(names)-1))
        dish = names[page]
        unknown = sum(v['аллергены'] == 'Не указаны — уточните у кухни' for v in new.values())
        msg = (f'{title} • Предпросмотр импорта\n'
               f'Новых: {len(new)}. Уже в меню (пропущены): {skipped}.\n'
               f'Без данных об аллергенах: {unknown}.\n'
               f'Карточка {page+1} из {len(names)}\n\n'
               + card(dish, new[dish]) + '\n\nКатегория: ' + new[dish]['категория'] +
               '\n\nПроверьте состав и аллергены перед импортом всех новых блюд.')
        arrows = ([ui.PREV] if page else []) + ([ui.NEXT] if page+1 < len(names) else [])
        rows = [arrows] if arrows else []
        rows.extend([[ui.IMPORT_SAVE], [ui.CANCEL]])
        return msg, ui.keyboard(rows), dict(step='import_preview', scope=scope, expires=now+1200,
                                            rev=venue['revision'], new=new, skipped=skipped, page=page)

    if document:
        if not manager:
            return done('Недостаточно прав для импорта меню.')
        if not import_access(db, uid, owner, dialog):
            return admin_done('Откройте «Импорт меню» заново в админ-панели.')
        if import_error:
            return import_prompt(import_error + '\n\n')
        existing = {normalize(dish) for dish in menu}
        new = {name: details for name, details in (imported or {}).items() if normalize(name) not in existing}
        skipped = len(imported or {}) - len(new)
        if not new:
            return admin_done(f'Новых блюд нет. Уже в меню: {skipped}. Ничего не изменено.')
        return import_preview(new, skipped)

    if text in (ui.IMPORT, '/import'):
        return import_prompt() if manager and owner else done('Недостаточно прав.')

    if text == ui.IMPORT_TEMPLATE:
        if not manager or not import_access(db, uid, owner, dialog):
            return done('Откройте «Импорт меню» в админ-панели.')
        msg, keyboard, next_step = import_prompt()
        return ImportTemplates(msg), keyboard, next_step

    if text == ui.IMPORT_SAVE:
        if not manager:
            return done('Недостаточно прав.')
        if step != 'import_preview' or not import_access(db, uid, owner, dialog):
            return admin_done('Подтверждение устарело. Загрузите файл заново.')
        existing = {normalize(dish) for dish in menu}
        if any(normalize(dish) in existing for dish in dialog['new']):
            return admin_done('Меню изменилось. Загрузите файл заново.')
        menu.update(dialog['new'])
        venue['revision'] += 1
        return admin_done(f'✅ {title} • Импорт завершён. Добавлено: {len(dialog["new"])}. '
                          f'Пропущено: {dialog["skipped"]}.')

    if manager and step == 'import_preview' and text in (ui.PREV, ui.NEXT):
        if not import_access(db, uid, owner, dialog):
            return admin_done('Меню изменилось. Загрузите файл заново.')
        return import_preview(dialog['new'], dialog['skipped'],
                              dialog['page'] + (1 if text == ui.NEXT else -1))

    if text in (ui.SUPPORT, '❓ Помощь', '/help', '/support'):
        if not owner:
            return done('Поддержка пока недоступна.')
        return ask('💬 Поддержка\nНапишите ваше сообщение одним текстом (до 2000 символов). '
                   'Оно вместе с вашим именем, Telegram ID и рестораном будет отправлено владельцу. '
                   'Не указывайте пароли или другие конфиденциальные данные.', 'support')
    if step == 'support' and text not in (ui.CANCEL, '/cancel', ui.HOME, '/start'):
        if shared is not None or forwarded is not None or not text or text.startswith('/') or len(text) > 2000:
            return ask('Отправьте обычное текстовое сообщение до 2000 символов или нажмите «Отмена».', 'support')
        if not owner:
            return done('Поддержка пока недоступна.')
        return SupportRequest(text, title, role), ui.home(role), dict(
            step='support', scope=scope, expires=now+1200)

    def promotion_prompt(note=''):
        rid = secrets.randbelow(2**30-1)+1
        candidates = [(target, person) for target, person in staff.items()
                      if person['venue']==vid and person['role']=='waiter' and target != owner]
        page_size = 8
        offset = 0
        if step == 'promote' and text in (ui.PREV,ui.NEXT):
            offset = max(0,dialog['offset'] + (page_size if text==ui.NEXT else -page_size))
            if offset >= len(candidates):
                offset = 0
        options = {}
        for target, person in candidates[offset:offset+page_size]:
            label = ' '.join(person['name'].split())[:36]
            options[f'⬆️ {label} · {target}'] = (target, person.copy())
        labels = list(options)
        if offset:
            labels.append(ui.PREV)
        if len(candidates)>offset+page_size:
            labels.append(ui.NEXT)
        prompt = (f'{title} • Назначение администратора\n'
                  'Выберите контакт Telegram или перешлите сюда сообщение самого сотрудника.')
        if candidates:
            prompt += '\nДля повышения официанта нажмите его имя ниже.'
        return note+prompt, ui.promotion_keyboard(rid,labels), dict(
            step='promote', request_id=rid, options=options, offset=offset,
            scope=scope, expires=now+1200)

    if forwarded is not None:
        if role != 'owner' or step != 'promote':
            return done('Для выбора по пересылке владелец должен сначала отправить /promote.')
        sender = getattr(forwarded, 'sender_user', None)
        if not sender or sender.is_bot:
            return promotion_prompt('Telegram скрыл автора или это не личное сообщение. Выберите по имени или ID.\n')
        shared = UsersShared(request_id=dialog['request_id'],users=[SharedUser(
            user_id=sender.id, first_name=sender.first_name, last_name=sender.last_name,
            username=sender.username)])
    elif text in ('/promote', ui.PICK_ADMINS):
        return promotion_prompt() if role=='owner' else done('Недостаточно прав.')
    elif step == 'promote' and role=='owner' and text in (ui.PREV,ui.NEXT,ui.ONE,ui.MANY):
        return promotion_prompt()
    elif step == 'promote' and role=='owner' and text in dialog['options']:
        target, snapshot = dialog['options'][text]
        if staff.get(target) != snapshot:
            return promotion_prompt('Список изменился. Выберите сотрудника заново.\n')
        shared = UsersShared(request_id=dialog['request_id'],users=[SharedUser(
            user_id=int(target),first_name=snapshot['name'])])

    if shared is not None:
        if not manager or (role!='owner' and shared.request_id < 0):
            return done('Недостаточно прав.')
        as_admin = step == 'promote'
        if as_admin and role != 'owner':
            return done('Недостаточно прав.')
        valid = {dialog.get('request_id'):10} if step == 'panel' else {}
        if as_admin:
            valid = {dialog['request_id']:1, dialog['request_id']+1:10}
        if not 1 <= len(shared.users) <= valid.get(shared.request_id,0):
            return admin_done('Выбор устарел. Выберите сотрудников заново.')
        selected = {}
        for person in shared.users:
            target = str(person.user_id)
            existing = staff.get(target)
            if person.user_id <= 0 or target in (uid, owner):
                continue
            if existing and not (as_admin and existing['role']=='waiter' and existing['venue']==vid):
                continue
            full = ' '.join(filter(None, (person.first_name, person.last_name)))
            full = ' '.join(full.split())[:60]
            if person.username:
                full += f' @{person.username}'
            selected[target] = full.strip() or ('Администратор' if as_admin else 'Официант')
        if not selected:
            return admin_done('Нет новых сотрудников. Действующие роли и доступы сохранены.')
        if as_admin:
            lines = [f'{title} • Назначить администраторами?']
            for target, label in selected.items():
                status = ' • повышение' if target in staff else ''
                lines.append(f'{label} · {target}{status}')
            if len(selected) != len(shared.users):
                lines.append('Повторы и недоступные для назначения аккаунты пропущены.')
            lines.append('Права на изменение меню и управление официантами.')
            buttons = [ui.GRANT_ADMINS]
            if len(selected) == 1:
                buttons.append(ui.LINK_ADMIN)
                lines.append('Личная ссылка выдаст права только после перехода.')
            return ask('\n'.join(lines), 'confirm_admins', buttons, selected=selected,
                       previous={k:staff.get(k) for k in selected})
        lines = [f'{title} • Добавить как официантов?']
        lines.extend(f'{value} · {target}' for target,value in selected.items())
        if len(selected) != len(shared.users):
            lines.append('Повторы и аккаунты с доступом пропущены.')
        lines.append('Они смогут смотреть меню без права редактирования.')
        return ask('\n'.join(lines), 'confirm_staff', [ui.GRANT], selected=selected)

    if text in (ui.GRANT_ADMINS, ui.LINK_ADMIN):
        if role != 'owner':
            return done('Недостаточно прав.')
        if step != 'confirm_admins':
            return admin_done('Сначала выберите администраторов.')
        selected = dialog['selected']
        if any(target == owner or staff.get(target) != dialog['previous'][target]
               for target in selected):
            return admin_done('Список сотрудников изменился. Повторите выбор.')
        if text == ui.LINK_ADMIN and len(selected) != 1:
            return admin_done('Для персональной ссылки выберите одного человека.')
        db['links'] = {k:v for k,v in links.items()
                       if v['until'] > now and v.get('target') not in selected}
        if text == ui.LINK_ADMIN:
            target, label = next(iter(selected.items()))
            code = secrets.token_urlsafe(24)
            db['links'][digest(code)] = dict(by=uid, venue=vid, until=now+86400,
                                              role='admin', target=target)
            return admin_done(f'{title} • Личная ссылка администратора для {label} на 24 часа.\n'
                              f'https://t.me/{username}?start={code}')
        for target, label in selected.items():
            staff[target] = dict(role='admin', name=label, venue=vid, grant=secrets.token_hex(8))
        return admin_done(f'{title} • Назначено администраторов: {len(selected)}.\n'
                          f'Доступ уже выдан. Для входа — /admin или https://t.me/{username}?start=staff')

    if text == ui.GRANT:
        if not manager:
            return done('Недостаточно прав.')
        if step != 'confirm_staff':
            return admin_done('Сначала выберите официантов.')
        selected = dialog['selected']
        if any(target in staff or target in (uid, owner) for target in selected):
            return admin_done('Список сотрудников изменился. Повторите выбор.')
        for target, label in selected.items():
            staff[target] = dict(role='waiter', name=label, venue=vid, grant=secrets.token_hex(8))
        return admin_done(
            f'{title} • Добавлено официантов: {len(selected)}.\n'
            'Доступ уже выдан. Для первого входа отправьте им ссылку на бота. '
            'Сама ссылка прав не даёт.\n'
            f'https://t.me/{username}?start=staff')

    if text in ('/start', ui.HOME) or text.startswith('/start '):
        return done(f'{title} • Введите название блюда или выберите действие.')
    if text in (ui.CANCEL, '/cancel'):
        if manager and step in admin_steps:
            return admin_done('Действие отменено.')
        return done(f'{title} • Введите название блюда или выберите действие.')
    def view(message, rows, step, **data):
        return message, ui.keyboard(rows), dict(step=step, scope=scope, expires=now+1200, **data)

    def listings(matches, label, page=0):
        size = 6
        count = (len(matches)+size-1)//size
        page = max(0, min(page, count-1))
        shown = matches[page*size:(page+1)*size]
        lines = [f'{label} • {len(matches)}']
        if count > 1:
            lines.append(f'Страница {page+1} из {count}')
        lines.extend(f'{i}. {item}' for i,item in enumerate(shown, 1))
        lines.append('Выберите номер или введите новый запрос.')
        numbers = [str(i+1) for i in range(len(shown))]
        arrows = ([ui.PREV] if page else []) + ([ui.NEXT] if page+1<count else [])
        rows = [numbers[i:i+3] for i in range(0,len(numbers),3)]
        if arrows:
            rows.append(arrows)
        rows.append([ui.CATEGORIES, ui.HOME])
        return view('\n'.join(lines), rows, 'pick', matches=matches, label=label,
                    page=page, shown=shown, rev=venue['revision'])

    def delete_categories():
        groups = sections(menu)
        if not groups:
            return admin_done(f'{title} • Меню пока пустое.')
        buttons = {f'{label} · {len(items)}': label for label, items in groups.items()}
        return view(f'{title} • Удаление блюда\nВыберите категорию или введите название.',
                    ui.pairs(list(buttons)) + [[ui.SEARCH], [ui.CANCEL]], 'delete_select',
                    groups=buttons, matches=[], rev=venue['revision'])

    def delete_list(matches, label, page=0):
        size = 6
        count = (len(matches) + size - 1) // size
        page = max(0, min(page, count-1))
        shown = matches[page*size:(page+1)*size]
        options = {f'{i}. {dish}': dish for i, dish in enumerate(shown, 1)}
        lines = [f'{title} • Удаление блюда', f'{label} • {len(matches)}']
        if count > 1:
            lines.append(f'Страница {page+1} из {count}')
        lines.append('Нажмите на нужное блюдо. Затем подтвердите удаление.')
        rows = [[option] for option in options]
        arrows = ([ui.PREV] if page else []) + ([ui.NEXT] if page+1<count else [])
        if arrows:
            rows.append(arrows)
        rows.extend([[ui.CATEGORIES, ui.SEARCH], [ui.CANCEL]])
        return view('\n'.join(lines + list(options)), rows, 'delete_select',
                    matches=shown, all_matches=matches, options=options,
                    label=label, page=page, rev=venue['revision'])

    if text in (ui.MENU, ui.CATEGORIES, '/menu') and not (manager and step == 'delete_select' and text == ui.CATEGORIES):
        groups = sections(menu)
        if not groups:
            return done('Меню пока пустое.')
        buttons = {f'{label} · {len(items)}':label for label,items in groups.items()}
        return view(f'{title} • {len(menu)} позиций\nВыберите категорию или напишите название блюда.',
                    ui.pairs(list(buttons)) + [[ui.SEARCH, ui.HOME]], 'categories', buttons=buttons)
    if step == 'categories' and text in dialog['buttons']:
        group = dialog['buttons'][text]
        items = sections(menu).get(group)
        return listings(items,group) if items else done('Раздел пуст. Откройте меню заново.')
    if step in ('pick','detail') and text in (ui.PREV,ui.NEXT,ui.BACK,'1','2','3','4','5','6'):
        if dialog['rev'] != venue['revision']:
            return done('Меню изменилось. Повторите поиск.')
        if text.isdigit():
            if int(text) > len(dialog['shown']):
                return listings(dialog['matches'],dialog['label'],dialog['page'])
            dish = dialog['shown'][int(text)-1]
            return view(card(dish,menu[dish]), [[ui.BACK,ui.CATEGORIES],[ui.SEARCH,ui.HOME]],
                        'detail', **{k:dialog[k] for k in ('matches','label','page','shown','rev')})
        delta = {ui.PREV:-1,ui.NEXT:1,ui.BACK:0}[text]
        return listings(dialog['matches'],dialog['label'],dialog['page']+delta)
    if text == ui.SEARCH and not (manager and step == 'delete_select'):
        return done('Введите название или ингредиент. Например, «цез кур», «карбанара» или «что есть с авокадо».')
    if text in ('/admin', ui.ADMIN) or text in ui.MANAGE + ui.OWNER_ONLY:
        if not manager or (text in ui.OWNER_ONLY and role != 'owner'):
            return done('Недостаточно прав.')
        if text in ('/admin', ui.ADMIN):
            hint = '\nНазначить по сообщению или из списка — /promote.' if role == 'owner' else ''
            return admin_done(f'⚙️ Админ-панель • {title}\nВыберите действие.' + hint)
        if text == ui.PICK:
            return admin_done('Нажмите кнопку выбора официантов или создайте одноразовую ссылку.')
        if text == ui.INVITE:
            code = secrets.token_urlsafe(24)
            db['links'] = {k:v for k,v in links.items() if v['until'] > now}
            db['links'][digest(code)] = dict(by=uid, venue=vid, until=now+86400)
            return admin_done(f'{title} • Одноразовая ссылка официанта на 24 часа. Передайте лично.\n'
                        f'https://t.me/{username}?start={code}')
        if text == ui.STAFF:
            rows = [f"{v['name']} • {key} • " + ('администратор' if v['role']=='admin' else 'официант')
                    for key,v in staff.items() if v['venue']==vid]
            if role == 'owner':
                rows.extend('⏳ Приглашение администратора • ' + v['target']
                            for v in links.values() if v.get('role')=='admin'
                            and v['venue']==vid and v['until']>now)
            return admin_done(title + '\n' + ('\n'.join(rows) or 'Пока нет сотрудников.'))
        if text == ui.VENUES:
            return ask('Выберите ресторан по номеру.\n' + '\n'.join(
                f"{k}. {v['name']}" for k,v in venues.items()), 'switch')
        if text == ui.CREATE:
            return ask('Название нового ресторана с пустым меню?', 'create')
        if text in (ui.APPOINT, ui.REVOKE):
            return ask(f'{title} • Введите числовой Telegram ID сотрудника. Его можно узнать через /id.',
                       'target', op=text)
        if text == ui.ADD:
            return ask('Введите название нового блюда.', 'form', old=None, values=[], rev=venue['revision'])
        if text == ui.DELETE:
            return delete_categories()
        return ask('Введите точное название блюда из меню.', 'select', op=text)

    if role == 'owner' and step == 'switch':
        if text not in venues:
            return admin_done('Нет такого номера.')
        db['active'] = text
        return admin_done('Выбран ресторан «' + venues[text]['name'] + '».')
    if role == 'owner' and step == 'create':
        if not 1 <= len(text) <= 64 or '\n' in text or any(
                v['name'].casefold() == text.casefold() for v in venues.values()):
            return admin_done('Введите другое название длиной до 64 символов.')
        key = str(len(venues)+1)
        venues[key] = dict(name=text, menu={}, revision=0)
        db['active'] = key
        return admin_done(f'Создан и выбран ресторан «{text}».')
    if manager and step in ('target', 'grant'):
        op = dialog['op']
        target = text if step == 'target' else dialog['target']
        person = staff.get(target)
        if (not target.isascii() or not target.isdecimal() or len(target)>16 or target.startswith('0')
                or target == owner or (person and person['venue'] != vid)):
            return admin_done('Проверьте ID и выбранный ресторан.')
        if op == ui.APPOINT and role != 'owner':
            return admin_done('Только владелец назначает администраторов.')
        pending = [k for k,v in links.items() if v.get('target') == target
                   and v['venue']==vid and v['until']>now and role=='owner']
        if op == ui.REVOKE and not person and pending:
            if step == 'target':
                return ask(f'{title} • Отменить приглашение администратора {target}?',
                           'grant', [ui.SAVE], op=op, target=target, previous=None, pending=pending)
            if text != ui.SAVE or pending != dialog.get('pending'):
                return admin_done('Приглашение изменилось или действие отменено.')
            for k in pending:
                del links[k]
            return admin_done('Приглашение отозвано.')
        if op == ui.REVOKE and (not person or (person['role'] == 'admin' and role != 'owner')):
            return admin_done('Нет прав на отзыв доступа или сотрудник не найден.')
        if step == 'target':
            return ask(f"{title} • {op}\nID {target} • {(person or {}).get('name','новый сотрудник')}",
                       'grant', [ui.SAVE], op=op, target=target, previous=person)
        if text != ui.SAVE or dialog['previous'] != person:
            return admin_done('Отменено. Проверьте текущий список сотрудников.')
        if op == ui.APPOINT:
            db['links'] = {k:v for k,v in links.items() if v.get('target') != target}
            staff[target] = dict(role='admin', venue=vid, name=(person or {}).get('name','Администратор'),
                                 grant=secrets.token_hex(8))
            return admin_done('Администратор назначен. Попросите его отправить /start.')
        del staff[target]
        db['links'] = {k:v for k,v in links.items() if v['by'] != target and v.get('target') != target}
        return admin_done('Доступ отозван.')

    if text == ui.CONFIRM and step != 'delete':
        return (admin_done('Подтверждение устарело. Начните удаление заново через админ-панель.')
                if manager else done('Недостаточно прав.'))

    if manager and step == 'delete_select':
        if dialog['rev'] != venue['revision']:
            return admin_done('Меню изменилось. Начните удаление заново.')
        if text == ui.CATEGORIES:
            return delete_categories()
        if text == ui.SEARCH:
            return view(f'{title} • Введите название блюда для удаления.',
                        [[ui.CATEGORIES], [ui.CANCEL]], 'delete_select',
                        matches=[], rev=venue['revision'])
        if text in dialog.get('groups', {}):
            group = dialog['groups'][text]
            return delete_list(sections(menu)[group], group)
        if text in (ui.PREV, ui.NEXT) and 'all_matches' in dialog:
            delta = -1 if text == ui.PREV else 1
            return delete_list(dialog['all_matches'], dialog['label'], dialog['page'] + delta)
        query = normalize(text)
        exact = [dish for dish in menu if normalize(dish) == query]
        if text in dialog.get('options', {}):
            old = dialog['options'][text]
        elif text in menu:
            old = text
        elif len(exact) == 1:
            old = exact[0]
        elif text.isascii() and text.isdecimal() and 1 <= int(text) <= len(dialog['matches']):
            old = dialog['matches'][int(text)-1]
        else:
            # Search only names: an ingredient match must not suggest unrelated dishes for deletion.
            candidates = exact or ([dish for dish in menu if query in normalize(dish)] if len(query) >= 2 else [])
            if not candidates and len(query) >= 2:
                candidates = search({dish: {'состав': ''} for dish in menu}, text)
            if not candidates:
                return view(f'{title} • Блюдо не найдено. Введите другое название или выберите категорию.',
                            [[ui.CATEGORIES], [ui.CANCEL]], 'delete_select', matches=[], rev=venue['revision'])
            return delete_list(candidates, 'Результаты поиска')
        return ask(f'Удалить «{old}» из меню «{title}»?', 'delete', [ui.CONFIRM],
                   old=old, rev=venue['revision'])

    if manager and step == 'select':
        old = next((k for k in menu if normalize(k)==normalize(text)), None)
        if not old:
            return admin_done('Блюдо не найдено. Проверьте название в меню.')
        args = dict(old=old, rev=venue['revision'])
        if dialog['op'] == ui.DELETE:
            return ask(f'Удалить «{old}» из меню «{title}»?', 'delete', [ui.CONFIRM], **args)
        return ask(card(old, menu[old])+'\n\nНовое название или оставьте прежнее.',
                   'form', ['Оставить'], values=[], **args)

    if manager and step in ('delete','form','save','category'):
        old = dialog['old']
        if dialog['rev'] != venue['revision']:
            return admin_done('Меню изменилось. Откройте блюдо заново.')
        if step == 'delete':
            if old not in menu:
                return admin_done('Блюдо уже отсутствует. Откройте меню заново.')
            if text != ui.CONFIRM:
                return admin_done('Удаление отменено.')
            del menu[old]
            venue['revision'] += 1
            return admin_done(f'Удалено • {old}')
        values = dialog['values'][:]
        if step == 'form':
            index = len(values)
            if old and text == 'Оставить':
                text = old if not index else menu[old][FIELDS[index-1]]
            if not text or len(text) > [100, 800, 350, 350][index] or text.startswith('/'):
                return admin_done('Поле пустое или слишком длинное. Начните заново.')
            if not index and (len(normalize(text)) < 2 or '\n' in text or
                              any(normalize(k)==normalize(text) and k != old for k in menu)):
                return admin_done('Название уже занято или некорректно.')
            values.append(text)
            params = dict(old=old, values=values, rev=dialog['rev'])
            if len(values) < 4:
                label = LABELS[len(values)]
                hint = '\nСейчас: '+display(menu[old][FIELDS[index]]) if old else ''
                return ask(label + hint, 'form', ['Оставить'] if old else [], **params)
            group = category(old or values[0],menu[old] if old else {})
            return view(title+'\n'+card(values[0],dict(zip(FIELDS,values[1:])))+
                        f'\n\nРаздел • {group}\nСохраните или выберите другой раздел.',
                        [[ui.SAVE,ui.CANCEL]]+ui.pairs(list(GROUPS)), 'category', group=group, **params)
        group = dialog['group']
        if text in GROUPS:
            return ask(f'{title} • {text}\n'+card(values[0],dict(zip(FIELDS,values[1:]))),
                       'save',[ui.SAVE],group=text,values=values,old=old,rev=dialog['rev'])
        if text != ui.SAVE:
            return admin_done('Изменения отменены.')
        if old:
            del menu[old]
        menu[values[0]] = dict(zip(FIELDS, values[1:]), категория=group)
        venue['revision'] += 1
        return admin_done('Сохранено • '+values[0])

    if manager and step == 'import_file':
        return import_prompt('Пришлите файл .xlsx или .docx.\n\n')
    if manager and step == 'import_preview':
        if not import_access(db, uid, owner, dialog):
            return admin_done('Меню изменилось. Загрузите файл заново.')
        return import_preview(dialog['new'], dialog['skipped'], dialog['page'])

    if excluded(text) and text not in menu:
        return done('Поиск не подтверждает отсутствие аллергенов. Уточните состав и риск контакта у кухни.')
    matches = search(menu, text)
    if len(matches) == 1:
        return done(card(matches[0], menu[matches[0]]))
    if matches:
        return listings(matches, '🔍 Найдено')
    return done('Блюдо не найдено. Попробуйте другое название или откройте меню.')

