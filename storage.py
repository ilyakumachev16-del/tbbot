"""Optimistic updates for one private Google spreadsheet."""
import base64
import hashlib
import hmac
import json
import re
import time
from copy import deepcopy

import aiohttp

from menu import menu_data


def initial():
    return dict(venues={'1': dict(name='Первый ресторан', menu=deepcopy(menu_data), revision=0)},
                active='1', staff={}, links={}, processed=[])


class Sheets:
    def __init__(self, url, key):
        if not re.fullmatch(r'https://script\.google\.com/macros/s/[\w-]+/exec', url) or len(key) < 32:
            raise ValueError('Check SHEETS_URL and SHEETS_KEY')
        self.url = url
        self.key = key.encode()

    async def request(self, op, **fields):
        body = json.dumps(dict(op=op, time=int(time.time()), **fields), ensure_ascii=False)
        sig = base64.b64encode(hmac.digest(self.key, body.encode(), hashlib.sha256)).decode()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as session:
            async with session.post(self.url, json=dict(body=body, signature=sig)) as response:
                response.raise_for_status()
                result = await response.json(content_type=None)
        if result.get('error') not in (None, 'conflict'):
            raise ValueError('Sheet unavailable')
        return result

    async def apply(self, uid, mid, action):
        marker = f'{uid}:{mid}'
        for _ in range(3):
            data = await self.request('read')
            version = data['version']
            state = initial() if version == 0 else data['state']
            if marker in state['processed']:
                return None
            before = deepcopy(state)
            answer = action(state)
            if version and before == state:
                return answer
            state['processed'] = state['processed'][-199:] + [marker]
            saved = await self.request('write', version=version, state=state)
            if saved.get('version') == version + 1:
                return answer
        raise RuntimeError('Concurrent update')
