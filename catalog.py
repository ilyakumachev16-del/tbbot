"""Menu actions shared by read-only and staff modes."""
import re

FIELDS = ('состав', 'аллергены', 'пары')
LABELS = ('Название', 'Состав', 'Аллергены', 'Товары-пары')


def normalize(text):
    return ' '.join(re.sub(r'[^а-яa-z0-9\s]', ' ', text.lower().replace('ё', 'е')).split())


def search(menu, text):
    query = normalize(text)
    if len(query) < 2:
        return []
    matches = []
    for dish in menu:
        name = normalize(dish)
        if name == query:
            return [dish]
        shared = len(set(query.split()) & set(name.split()))
        score = 140 if query in name or name in query else shared * 35 + (50 if shared >= 2 else 0)
        if score >= 60:
            matches.append((score, dish))
    matches.sort(key=lambda pair: pair[0], reverse=True)
    if len(matches) > 1 and matches[0][0] - matches[1][0] > 50:
        return [matches[0][1]]
    return [dish for _, dish in matches[:6]]


def card(name, details):
    # Plain text: user content cannot inject Telegram HTML.
    return (f"🍽 {name}\n\n📋 Состав\n{details['состав']}\n\n"
            f"⚠️ Аллергены\n{details['аллергены']}\n\n🔗 Товары-пары\n{details['пары']}")


def pages(lines, limit=1800):
    page = ''
    for line in lines:
        if page and len(page) + len(line) >= limit:
            yield page
            page = ''
        page += line + '\n'
    if page:
        yield page.rstrip()
