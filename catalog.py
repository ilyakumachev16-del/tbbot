"""Menu actions shared by read-only and staff modes."""
import re
from difflib import SequenceMatcher
from functools import lru_cache

FIELDS = ('состав', 'аллергены', 'пары')
LABELS = ('Название', 'Состав', 'Аллергены', 'Товары-пары')


def normalize(text):
    return ' '.join(re.sub(r'[^а-яa-z0-9\s]', ' ', text.lower().replace('ё', 'е')).split())


# Keep spelling correction local. Ingredient matching uses exact terms and
# known inflections only, never guesses ingredients from allergens or pairings.

LAYOUT = str.maketrans("qwertyuiop[]asdfghjkl;'zxcvbnm,.", "йцукенгшщзхъфывапролджэячсмитьбю")
STOP = set('а и с со по в на из для под что есть покажи покажите мне блюда блюдо где какие у вас найти хочу'.split())
ALIASES = {
    'креветка': 'крев креветки креветок креветкой креветками креветка',
    'курица': 'кур курицей курица курицы куриный куриные куриная куриного куриную куриным',
    'говядина': 'гов говядиной говядины говяжий говяжья',
    'лосось': 'лос лососем лосося лосось',
    'грибы': 'гриб грибами грибов грибной грибные',
    'масло': 'маслом масла',
    'сыр': 'сыром сыра сыры',
    'цезарь': 'цез цезар caesar',
    'пицца': 'пиццы пиццу пицц pizza',
    'томат': 'томаты томатами томатный томатов помидор помидоры помидорами',
    'картофель': 'картошка картошкой картофелем картофельные картофеля',
    'барбекю': 'bbq ббк',
    'бургер': 'бургеры burger',
    'салат': 'салаты салата',
    'суп': 'супы супа',
    'пепперони': 'пеперони pepperoni',
    'томям': 'tomyam tomyum',
}
FORMS = {word: root for root, words in ALIASES.items() for word in words.split()}


def tokens(text):
    text = re.sub(r'\bтом ям\b', 'томям', normalize(text))
    text = re.sub(r'\bхот дог\b', 'хотдог', text)
    return [FORMS.get(w, w) for w in text.split() if w not in STOP and len(w)>1]


@lru_cache(maxsize=8192)
def similarity(word, candidate):
    if word == candidate:
        return 100
    if len(word) >= 3 and word not in {"фри", "сыр", "рис", "суп"} and candidate.startswith(word):
        return 92
    if len(word) >= 4 and candidate.endswith(word):
        return 87
    if min(len(word),len(candidate)) < 4 or abs(len(word)-len(candidate)) > 2:
        return 0
    if candidate in ALIASES:
        forms = ALIASES[candidate].split()
        if any(len(form) >= 5 and SequenceMatcher(None, word, form).ratio() >= 0.84 for form in forms):
            return 76
    ratio = SequenceMatcher(None, word, candidate).ratio()
    return int(85*ratio) if ratio >= (0.75 if min(len(word),len(candidate)) == 4 else 0.79) else 0


def excluded(text):
    return bool(set(normalize(text).split()) & {'без','кроме','исключить','нет','не','аллергия','нельзя'})


def search(menu, text):
    query = normalize(text)
    if len(query) < 2:
        return []
    for dish in menu:
        if normalize(dish) == query:
            return [dish]
    if excluded(text) or len(text)>160:
        return []
    words = tokens(text)
    if not words or len(words)>14:
        return []
    matches = []
    for dish, data in menu.items():
        title = tokens(dish)
        scores = [max((similarity(w,t) for t in title),default=0) for w in words]
        if not all(scores):
            ingredients = set(tokens(str(data['состав'])))
            scores = [s or (40 if w in ingredients else 0) for w,s in zip(words,scores)]
        if all(scores):
            matches.append((sum(scores),dish))
    if not matches and re.fullmatch(r"[a-z ;',.\[\]]+", text.lower()):
        fixed = text.lower().translate(LAYOUT)
        if fixed != text.lower():
            return search(menu, fixed)
    matches.sort(key=lambda pair: (-pair[0],len(pair[1]),pair[1]))
    if 'что' in query.split() or query.startswith(('с ', 'из ', 'блюда ')):
        return [dish for _, dish in matches]
    return [dish for score, dish in matches if score >= matches[0][0] - 25]


def display(value):
    return ', '.join(map(str, value)) if isinstance(value, list) else str(value)


def card(name, details):
    # Plain text: user content cannot inject Telegram HTML.
    return (f"🍽 {name}\n\n📋 Состав\n{display(details['состав'])}\n\n"
            f"⚠️ Аллергены\n{display(details['аллергены'])}\n\n🔗 Товары-пары\n{display(details['пары'])}")


def pages(lines, limit=1800):
    page = ''
    for line in lines:
        if page and len(page) + len(line) >= limit:
            yield page
            page = ''
        page += line + '\n'
    if page:
        yield page.rstrip()
